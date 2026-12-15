"""Hardened WebAuthn / Passkeys helper for the `/socials` review console.

Security properties:
- Uses Duo Labs `py_webauthn` (W3C WebAuthn L2/L3) — zero custom CBOR/COSE parsing
- RP ID and allowed Origin(s) are derived strictly from trusted server configuration
  (never from spoofable HTTP Host headers)
- Server-side 32-byte cryptographic challenges stored in SQLite, short TTL (5 min),
  and atomically consumed once before cryptographic verification (anti-replay)
- Persists and verifies authenticator `sign_count` (anti-cloning detection)
"""

from __future__ import annotations

import json
import logging
import secrets
from typing import Any
from urllib.parse import urlparse

log = logging.getLogger(__name__)

from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import bytes_to_base64url
from webauthn.helpers.exceptions import (
    InvalidAuthenticationResponse,
    InvalidRegistrationResponse,
    WebAuthnException,
)
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from ..config import NotMeConfig
from ..db import NotMeDB

_CHALLENGE_TTL_SECONDS = 300


def resolve_rp_and_origins(config: NotMeConfig) -> tuple[str, str, list[str]]:
    """Return `(rp_id, rp_name, expected_origins)` derived strictly from trusted config."""
    rp_name = (config.web.webauthn_rp_name or "NOT ME /socials").strip()
    configured_rp = (config.web.webauthn_rp_id or "").strip().lower()
    configured_origins = [o.strip().rstrip("/") for o in (config.web.webauthn_origins or []) if o.strip()]

    review_url = (config.notifications.email.review_url or "").strip()
    parsed = urlparse(review_url) if review_url else None

    if not configured_rp:
        host = (parsed.hostname or "").lower() if parsed else ""
        if host in ("", "127.0.0.1", "::1"):
            configured_rp = "localhost"
        elif host.startswith("www.") and host.count(".") >= 2:
            configured_rp = host[4:]
        else:
            configured_rp = host

    if not configured_origins:
        if parsed and parsed.scheme in ("http", "https") and parsed.netloc:
            origin = f"{parsed.scheme}://{parsed.netloc}"
            configured_origins = [origin]
            host = (parsed.hostname or "").lower()
            port_suffix = f":{parsed.port}" if parsed.port else ""
            if parsed.scheme == "https" and host and host != "localhost" and not host.replace(".", "").isdigit():
                if host.startswith("www."):
                    apex = f"https://{host[4:]}{port_suffix}"
                    if apex not in configured_origins:
                        configured_origins.append(apex)
                elif host == configured_rp:
                    www = f"https://www.{host}{port_suffix}"
                    if www not in configured_origins:
                        configured_origins.append(www)
        else:
            configured_origins = [f"http://localhost:{config.web.port}"]

    return configured_rp, rp_name, configured_origins


def _get_or_create_user_handle(db: NotMeDB, username: str) -> bytes:
    key = f"webauthn_user_handle:{username}"
    existing = db.get_state(key, "").strip()
    if existing:
        try:
            raw = base64url_to_bytes(existing)
            if len(raw) >= 16:
                return raw
        except Exception:
            pass
    handle = secrets.token_bytes(32)
    db.set_state(key, bytes_to_base64url(handle))
    return handle


def _to_descriptors(creds: list[dict[str, Any]]) -> list[PublicKeyCredentialDescriptor]:
    descriptors: list[PublicKeyCredentialDescriptor] = []
    valid_transports = {t.value: t for t in AuthenticatorTransport}
    for c in creds:
        cid = str(c.get("credential_id") or "").strip()
        if not cid:
            continue
        try:
            cid_bytes = base64url_to_bytes(cid)
        except Exception:
            continue
        transports = [
            valid_transports[t]
            for t in (c.get("transports") or [])
            if isinstance(t, str) and t in valid_transports
        ]
        descriptors.append(
            PublicKeyCredentialDescriptor(
                id=cid_bytes,
                transports=transports or None,
            )
        )
    return descriptors


class PasskeyManager:
    """Orchestrates WebAuthn passkey registration and authentication."""

    def __init__(self, config: NotMeConfig, db: NotMeDB) -> None:
        self.config = config
        self.db = db

    def rp_info(self) -> tuple[str, str, list[str]]:
        return resolve_rp_and_origins(self.config)

    def begin_registration(self, username: str) -> dict[str, Any]:
        rp_id, rp_name, _origins = self.rp_info()
        user_handle = _get_or_create_user_handle(self.db, username)
        existing = self.db.list_passkeys(username)
        challenge = secrets.token_bytes(32)
        challenge_id = secrets.token_urlsafe(24)

        options = generate_registration_options(
            rp_id=rp_id,
            rp_name=rp_name,
            user_id=user_handle,
            user_name=username,
            user_display_name=self.config.owner.name or username,
            challenge=challenge,
            timeout=120000,
            attestation=AttestationConveyancePreference.NONE,
            exclude_credentials=_to_descriptors(existing),
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=UserVerificationRequirement.PREFERRED,
            ),
        )
        self.db.create_webauthn_challenge(
            challenge_id=challenge_id,
            challenge_b64=bytes_to_base64url(challenge),
            kind="register",
            username=username,
            ttl_seconds=_CHALLENGE_TTL_SECONDS,
        )
        return {
            "challenge_id": challenge_id,
            "options": json.loads(options_to_json(options)),
        }

    def finish_registration(
        self,
        *,
        username: str,
        challenge_id: str,
        credential: dict[str, Any],
        label: str = "",
    ) -> dict[str, Any]:
        ch_row = self.db.consume_webauthn_challenge(challenge_id, expected_kind="register")
        if not ch_row or ch_row.get("username") != username:
            raise ValueError("Registračná výzva expirovala alebo bola už použitá.")

        rp_id, _rp_name, origins = self.rp_info()
        expected_challenge = base64url_to_bytes(ch_row["challenge_b64"])

        try:
            verified = verify_registration_response(
                credential=credential,
                expected_challenge=expected_challenge,
                expected_rp_id=rp_id,
                expected_origin=origins,
                require_user_presence=True,
                require_user_verification=False,
            )
        except (InvalidRegistrationResponse, WebAuthnException) as exc:
            resp_obj = credential.get("response") if isinstance(credential, dict) else None
            log.warning(
                "Passkey registration verify failed (%s): top_keys=%s resp_keys=%s",
                exc,
                sorted(credential.keys()) if isinstance(credential, dict) else type(credential).__name__,
                sorted(resp_obj.keys()) if isinstance(resp_obj, dict) else type(resp_obj).__name__,
            )
            raise ValueError(f"Overenie passkey zlyhalo: {exc}") from exc

        cred_id_b64 = bytes_to_base64url(verified.credential_id)
        if self.db.get_passkey_by_credential_id(cred_id_b64):
            raise ValueError("Tento passkey je už zaregistrovaný.")

        pub_key_b64 = bytes_to_base64url(verified.credential_public_key)
        transports = []
        resp_obj = credential.get("response") if isinstance(credential, dict) else None
        if isinstance(resp_obj, dict) and isinstance(resp_obj.get("transports"), list):
            transports = [str(t) for t in resp_obj["transports"] if isinstance(t, str)][:8]

        clean_label = (label or "").strip()[:120] or f"Passkey ({verified.credential_device_type.value})"
        pk_id = self.db.add_passkey(
            username=username,
            credential_id=cred_id_b64,
            public_key_b64=pub_key_b64,
            sign_count=verified.sign_count,
            transports=transports,
            device_type=verified.credential_device_type.value,
            backed_up=verified.credential_backed_up,
            label=clean_label,
        )
        return {
            "id": pk_id,
            "label": clean_label,
            "device_type": verified.credential_device_type.value,
            "backed_up": verified.credential_backed_up,
            "sign_count": verified.sign_count,
        }

    def begin_authentication(self) -> dict[str, Any]:
        username = self.config.web.admin_username
        creds = self.db.list_passkeys(username)
        if not creds:
            raise ValueError("Pre tento účet zatiaľ nie je zaregistrovaný žiadny passkey.")

        rp_id, _rp_name, _origins = self.rp_info()
        challenge = secrets.token_bytes(32)
        challenge_id = secrets.token_urlsafe(24)

        options = generate_authentication_options(
            rp_id=rp_id,
            challenge=challenge,
            timeout=120000,
            allow_credentials=_to_descriptors(creds),
            user_verification=UserVerificationRequirement.PREFERRED,
        )
        self.db.create_webauthn_challenge(
            challenge_id=challenge_id,
            challenge_b64=bytes_to_base64url(challenge),
            kind="login",
            username=username,
            ttl_seconds=_CHALLENGE_TTL_SECONDS,
        )
        return {
            "challenge_id": challenge_id,
            "options": json.loads(options_to_json(options)),
        }

    def finish_authentication(
        self,
        *,
        challenge_id: str,
        credential: dict[str, Any],
    ) -> dict[str, Any]:
        ch_row = self.db.consume_webauthn_challenge(challenge_id, expected_kind="login")
        if not ch_row:
            raise ValueError("Prihlasovacia výzva expirovala alebo bola už použitá.")

        raw_id = str((credential or {}).get("id") or (credential or {}).get("rawId") or "").strip()
        if not raw_id:
            raise ValueError("Chýba identifikátor passkey.")

        stored = self.db.get_passkey_by_credential_id(raw_id)
        if not stored or stored.get("username") != self.config.web.admin_username:
            raise ValueError("Neznámy alebo neregistrovaný passkey.")

        rp_id, _rp_name, origins = self.rp_info()
        expected_challenge = base64url_to_bytes(ch_row["challenge_b64"])
        pub_key = base64url_to_bytes(stored["public_key_b64"])

        try:
            verified = verify_authentication_response(
                credential=credential,
                expected_challenge=expected_challenge,
                expected_rp_id=rp_id,
                expected_origin=origins,
                credential_public_key=pub_key,
                credential_current_sign_count=int(stored.get("sign_count") or 0),
                require_user_verification=False,
            )
        except (InvalidAuthenticationResponse, WebAuthnException) as exc:
            resp_obj = credential.get("response") if isinstance(credential, dict) else None
            log.warning(
                "Passkey authentication verify failed (%s): top_keys=%s resp_keys=%s",
                exc,
                sorted(credential.keys()) if isinstance(credential, dict) else type(credential).__name__,
                sorted(resp_obj.keys()) if isinstance(resp_obj, dict) else type(resp_obj).__name__,
            )
            raise ValueError(f"Overenie passkey zlyhalo: {exc}") from exc

        self.db.update_passkey_usage(
            raw_id,
            sign_count=verified.new_sign_count,
            backed_up=verified.credential_backed_up,
        )
        return {
            "username": stored["username"],
            "passkey_id": stored["id"],
            "label": stored.get("label") or "",
            "user_verified": verified.user_verified,
            "sign_count": verified.new_sign_count,
        }
