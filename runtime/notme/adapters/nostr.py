"""Native Nostr adapter (kind:1 mentions/replies, NIP-04 kind:4 DMs, NIP-51 kind:10000 mute).

Pure-Python secp256k1 BIP-340 Schnorr signing & ECDH (zero native C build issues
across Python 3.11–3.14) + cryptography AES-256-CBC + asyncio websockets.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import time
from datetime import datetime, timezone
from typing import Any

import websockets
from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from ..config import AccountConfig
from ..db import NotMeDB
from ..models import ChannelTier, InboundMessage, MessageKind, OutboundTextOnly
from ..standard import NotMeStandard
from .base import BaseChannelAdapter
from .postiz_loader import PostizCredentialLoader

log = logging.getLogger(__name__)

DEFAULT_RELAYS = [
    "wss://relay.damus.io",
    "wss://nos.lol",
    "wss://relay.primal.net",
    "wss://relay.snort.social",
]

# ---------------------------------------------------------------------------
# Pure-Python secp256k1 BIP-340 Schnorr & ECDH (reference algorithm)
# ---------------------------------------------------------------------------
_P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
_N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
_GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
_GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8
_G = (_GX, _GY)


def _point_add(p1: tuple[int, int] | None, p2: tuple[int, int] | None) -> tuple[int, int] | None:
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2 and y1 != y2:
        return None
    if x1 == x2:
        lam = (3 * x1 * x1 * pow(2 * y1, _P - 2, _P)) % _P
    else:
        lam = ((y2 - y1) * pow(x2 - x1, _P - 2, _P)) % _P
    x3 = (lam * lam - x1 - x2) % _P
    y3 = (lam * (x1 - x3) - y1) % _P
    return (x3, y3)


def _point_mul(p: tuple[int, int] | None, n: int) -> tuple[int, int] | None:
    r: tuple[int, int] | None = None
    addend = p
    k = n % _N
    while k:
        if k & 1:
            r = _point_add(r, addend)
        addend = _point_add(addend, addend)
        k >>= 1
    return r


def _lift_x(x: int) -> tuple[int, int]:
    y_sq = (pow(x, 3, _P) + 7) % _P
    y = pow(y_sq, (_P + 1) // 4, _P)
    if pow(y, 2, _P) != y_sq:
        raise ValueError("Invalid secp256k1 x-only pubkey")
    return (x, y if y % 2 == 0 else _P - y)


def _tagged_hash(tag: str, msg: bytes) -> bytes:
    th = hashlib.sha256(tag.encode("ascii")).digest()
    return hashlib.sha256(th + th + msg).digest()


def privkey_to_xonly_hex(privkey_bytes: bytes) -> str:
    d0 = int.from_bytes(privkey_bytes, "big")
    if not (1 <= d0 < _N):
        raise ValueError("Invalid secp256k1 private key")
    pt = _point_mul(_G, d0)
    assert pt is not None
    return pt[0].to_bytes(32, "big").hex()


def bip340_sign(msg32: bytes, privkey_bytes: bytes, aux_rand: bytes | None = None) -> bytes:
    d0 = int.from_bytes(privkey_bytes, "big")
    if not (1 <= d0 < _N):
        raise ValueError("Invalid secp256k1 private key")
    pt = _point_mul(_G, d0)
    assert pt is not None
    d = d0 if pt[1] % 2 == 0 else _N - d0
    aux = aux_rand if aux_rand is not None else secrets.token_bytes(32)
    t = bytes(a ^ b for a, b in zip(d.to_bytes(32, "big"), _tagged_hash("BIP0340/aux", aux)))
    px = pt[0].to_bytes(32, "big")
    rand = _tagged_hash("BIP0340/nonce", t + px + msg32)
    k0 = int.from_bytes(rand, "big") % _N
    if k0 == 0:
        raise RuntimeError("Degenerate BIP-340 nonce")
    R = _point_mul(_G, k0)
    assert R is not None
    k = k0 if R[1] % 2 == 0 else _N - k0
    rx = R[0].to_bytes(32, "big")
    e = int.from_bytes(_tagged_hash("BIP0340/challenge", rx + px + msg32), "big") % _N
    sig = rx + ((k + e * d) % _N).to_bytes(32, "big")
    return sig


def bip340_verify(msg32: bytes, pubkey_xonly_bytes: bytes, sig64: bytes) -> bool:
    if len(pubkey_xonly_bytes) != 32 or len(sig64) != 64:
        return False
    try:
        P = _lift_x(int.from_bytes(pubkey_xonly_bytes, "big"))
    except ValueError:
        return False
    r = int.from_bytes(sig64[:32], "big")
    s = int.from_bytes(sig64[32:], "big")
    if r >= _P or s >= _N:
        return False
    e = int.from_bytes(_tagged_hash("BIP0340/challenge", sig64[:32] + pubkey_xonly_bytes + msg32), "big") % _N
    R = _point_add(_point_mul(_G, s), _point_mul(P, _N - e))
    return R is not None and (R[1] % 2 == 0) and R[0] == r


# Minimal Bech32 decoder for nsec1... / npub1... (BIP-173)
_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"


def _bech32_polymod(values: list[int]) -> int:
    gen = [0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3]
    chk = 1
    for v in values:
        b = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i in range(5):
            chk ^= gen[i] if ((b >> i) & 1) else 0
    return chk


def _bech32_hrp_expand(hrp: str) -> list[int]:
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def decode_bech32_hex(bech: str) -> tuple[str, str]:
    """Decode nsec1.../npub1... into (hrp, 64-char hex)."""
    s = bech.strip().lower()
    pos = s.rfind("1")
    if pos < 1 or pos + 7 > len(s):
        raise ValueError("Invalid bech32 string")
    hrp = s[:pos]
    data = [_BECH32_CHARSET.index(c) for c in s[pos + 1 :]]
    if _bech32_polymod(_bech32_hrp_expand(hrp) + data) != 1:
        raise ValueError("Invalid bech32 checksum")
    acc = 0
    bits = 0
    out = bytearray()
    for v in data[:-6]:
        acc = (acc << 5) | v
        bits += 5
        while bits >= 8:
            bits -= 8
            out.append((acc >> bits) & 0xFF)
    return hrp, out.hex()


def parse_privkey_bytes(secret_str: str) -> bytes:
    raw = secret_str.strip()
    if raw.lower().startswith("nsec1"):
        hrp, hex_val = decode_bech32_hex(raw)
        if hrp != "nsec":
            raise ValueError(f"Expected nsec key, got {hrp}")
        return bytes.fromhex(hex_val)
    return bytes.fromhex(raw)


def sign_nostr_event(privkey_bytes: bytes, kind: int, content: str, tags: list[list[str]]) -> dict[str, Any]:
    pubkey_hex = privkey_to_xonly_hex(privkey_bytes)
    created_at = int(time.time())
    serialized = json.dumps(
        [0, pubkey_hex, created_at, kind, tags, content],
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    event_id = hashlib.sha256(serialized).digest()
    sig = bip340_sign(event_id, privkey_bytes).hex()
    return {
        "id": event_id.hex(),
        "pubkey": pubkey_hex,
        "created_at": created_at,
        "kind": kind,
        "tags": tags,
        "content": content,
        "sig": sig,
    }


def _nip04_shared_secret(privkey_bytes: bytes, peer_xonly_hex: str) -> bytes:
    peer_pt = _lift_x(int.from_bytes(bytes.fromhex(peer_xonly_hex), "big"))
    shared = _point_mul(peer_pt, int.from_bytes(privkey_bytes, "big"))
    assert shared is not None
    return shared[0].to_bytes(32, "big")


def nip04_decrypt(privkey_bytes: bytes, sender_pubkey_hex: str, payload: str) -> str:
    if "?iv=" not in payload:
        raise ValueError("Invalid NIP-04 ciphertext")
    ct_b64, iv_b64 = payload.split("?iv=", 1)
    ct = base64.b64decode(ct_b64)
    iv = base64.b64decode(iv_b64)
    key = _nip04_shared_secret(privkey_bytes, sender_pubkey_hex)
    dec = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    padded = dec.update(ct) + dec.finalize()
    unpadder = sym_padding.PKCS7(128).unpadder()
    return (unpadder.update(padded) + unpadder.finalize()).decode("utf-8", errors="replace")


def nip04_encrypt(privkey_bytes: bytes, recipient_pubkey_hex: str, plaintext: str) -> str:
    key = _nip04_shared_secret(privkey_bytes, recipient_pubkey_hex)
    iv = secrets.token_bytes(16)
    padder = sym_padding.PKCS7(128).padder()
    padded = padder.update(plaintext.encode("utf-8")) + padder.finalize()
    enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    ct = enc.update(padded) + enc.finalize()
    return f"{base64.b64encode(ct).decode('ascii')}?iv={base64.b64encode(iv).decode('ascii')}"


class NostrAdapter(BaseChannelAdapter):
    """Native Nostr mentions + NIP-04 DM + NIP-51 mute list adapter."""

    def __init__(
        self,
        account: AccountConfig,
        db: NotMeDB,
        standard: NotMeStandard,
        postiz: PostizCredentialLoader | None = None,
    ) -> None:
        super().__init__(account, db, standard)
        self.postiz = postiz

    def _relays(self) -> list[str]:
        return list(self.account.settings.get("relays") or DEFAULT_RELAYS)

    def _resolve_privkey(self) -> bytes | None:
        env_var = str(self.account.settings.get("nsec_env") or "").strip()
        if env_var and os.environ.get(env_var):
            return parse_privkey_bytes(os.environ[env_var])
        integration_id = str(self.account.settings.get("postiz_integration_id") or "").strip()
        if integration_id and self.postiz:
            creds = self.postiz.get(integration_id)
            if creds:
                nsec = PostizCredentialLoader.extract_nostr_nsec(creds.token)
                return parse_privkey_bytes(nsec)
        return None

    def _pubkey_hex(self, privkey: bytes | None) -> str:
        if privkey:
            return privkey_to_xonly_hex(privkey)
        return str(self.account.settings.get("pubkey_hex") or "").strip()

    def poll(self) -> list[InboundMessage]:
        self._clear_error()
        privkey = self._resolve_privkey()
        pubkey = self._pubkey_hex(privkey)
        if not pubkey:
            self._record_error("Missing Nostr pubkey/nsec")
            log.warning("NostrAdapter %s missing pubkey/nsec", self.account.id)
            return []

        cursor_key = f"nostr_since:{self.account.id}"
        default_since = int(time.time()) - 86400 * 2
        since_ts = int(self.db.get_state(cursor_key, str(default_since)) or default_since)

        try:
            events = asyncio.run(self._fetch_events(pubkey, since_ts))
        except Exception as exc:
            self._record_error(f"Nostr poll failed: {exc}")
            log.warning("Nostr poll failed (%s): %s", self.account.id, exc)
            return []

        max_seen_ts = since_ts
        messages: list[InboundMessage] = []
        seen_ids: set[str] = set()

        for ev in events:
            eid = str(ev.get("id") or "")
            author_pk = str(ev.get("pubkey") or "")
            kind = int(ev.get("kind") or 0)
            created_at = int(ev.get("created_at") or 0)
            max_seen_ts = max(max_seen_ts, created_at)
            if not eid or eid in seen_ids or author_pk == pubkey:
                continue
            seen_ids.add(eid)
            if self.db.item_exists(self.account.id, eid):
                continue

            raw_content = str(ev.get("content") or "").strip()
            tags = ev.get("tags") or []
            ts_iso = datetime.fromtimestamp(created_at, tz=timezone.utc).isoformat() if created_at else ""

            if kind == 4:
                if not privkey:
                    continue
                try:
                    text = nip04_decrypt(privkey, author_pk, raw_content).strip()
                except Exception as exc:
                    log.debug("Failed decrypting NIP-04 DM %s: %s", eid[:10], exc)
                    continue
                if not text:
                    continue
                messages.append(
                    InboundMessage(
                        account_id=self.account.id,
                        account_name=self.account.name,
                        account_group=self.account.group,
                        platform="nostr",
                        tier=ChannelTier.TIER_2_READ,
                        kind=MessageKind.DM,
                        external_id=eid,
                        thread_id=f"dm:{author_pk}",
                        author_id=author_pk,
                        author_handle=author_pk[:12],
                        author_name=f"nostr:{author_pk[:12]}",
                        text=text,
                        timestamp=ts_iso,
                        meta={"event_id": eid, "author_pubkey": author_pk, "kind": 4},
                    )
                )
            elif kind == 1 and raw_content:
                parent_e = next((t[1] for t in tags if isinstance(t, list) and len(t) >= 2 and t[0] == "e"), "")
                messages.append(
                    InboundMessage(
                        account_id=self.account.id,
                        account_name=self.account.name,
                        account_group=self.account.group,
                        platform="nostr",
                        tier=ChannelTier.TIER_2_READ,
                        kind=MessageKind.COMMENT,
                        external_id=eid,
                        thread_id=parent_e or eid,
                        author_id=author_pk,
                        author_handle=author_pk[:12],
                        author_name=f"nostr:{author_pk[:12]}",
                        text=raw_content,
                        parent_post_id=parent_e,
                        permalink=f"https://njump.me/{eid}",
                        timestamp=ts_iso,
                        meta={"event_id": eid, "author_pubkey": author_pk, "parent_e": parent_e, "kind": 1},
                    )
                )

        if max_seen_ts > since_ts:
            self.db.set_state(cursor_key, str(max_seen_ts))
        return messages

    async def _fetch_events(self, pubkey: str, since_ts: int) -> list[dict[str, Any]]:
        collected: dict[str, dict[str, Any]] = {}
        flt = {"kinds": [1, 4], "#p": [pubkey], "since": max(0, since_ts - 60), "limit": 40}

        async def _query_relay(relay: str) -> None:
            sub_id = secrets.token_hex(6)
            try:
                async with websockets.connect(relay, open_timeout=6, close_timeout=3) as ws:
                    await ws.send(json.dumps(["REQ", sub_id, flt]))
                    deadline = time.monotonic() + 5.0
                    while time.monotonic() < deadline:
                        try:
                            raw = await asyncio.wait_for(ws.recv(), timeout=1.5)
                        except asyncio.TimeoutError:
                            break
                        msg = json.loads(raw)
                        if not isinstance(msg, list) or not msg:
                            continue
                        if msg[0] == "EVENT" and len(msg) >= 3 and isinstance(msg[2], dict):
                            ev = msg[2]
                            if ev.get("id"):
                                collected[ev["id"]] = ev
                        elif msg[0] == "EOSE":
                            break
                    await ws.send(json.dumps(["CLOSE", sub_id]))
            except Exception as exc:
                log.debug("Nostr relay %s query error: %s", relay, exc)

        await asyncio.gather(*(_query_relay(r) for r in self._relays()))
        return sorted(collected.values(), key=lambda e: int(e.get("created_at") or 0))

    async def _publish_event(self, event: dict[str, Any]) -> bool:
        accepted = 0

        async def _send_one(relay: str) -> None:
            nonlocal accepted
            try:
                async with websockets.connect(relay, open_timeout=6, close_timeout=3) as ws:
                    await ws.send(json.dumps(["EVENT", event]))
                    raw = await asyncio.wait_for(ws.recv(), timeout=4.0)
                    res = json.loads(raw)
                    if isinstance(res, list) and len(res) >= 3 and res[0] == "OK" and res[2] is True:
                        accepted += 1
            except Exception as exc:
                log.debug("Nostr relay %s publish error: %s", relay, exc)

        await asyncio.gather(*(_send_one(r) for r in self._relays()))
        return accepted > 0

    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        privkey = self._resolve_privkey()
        if not privkey:
            return False
        author_pk = str(msg.meta.get("author_pubkey") or msg.author_id)
        if msg.kind == MessageKind.DM:
            encrypted = nip04_encrypt(privkey, author_pk, payload.text)
            ev = sign_nostr_event(privkey, kind=4, content=encrypted, tags=[["p", author_pk]])
        else:
            event_id = str(msg.meta.get("event_id") or msg.external_id)
            tags = [["e", event_id, "", "reply"], ["p", author_pk]]
            parent_e = str(msg.meta.get("parent_e") or "")
            if parent_e and parent_e != event_id:
                tags.insert(0, ["e", parent_e, "", "root"])
            ev = sign_nostr_event(privkey, kind=1, content=payload.text, tags=tags)
        return asyncio.run(self._publish_event(ev))

    def block_user(self, msg: InboundMessage) -> bool:
        """Mute abusive pubkey using NIP-51 kind:10000 mute list."""
        privkey = self._resolve_privkey()
        if not privkey:
            return False
        target_pk = str(msg.meta.get("author_pubkey") or msg.author_id)
        if len(target_pk) != 64:
            return False
        mute_key = f"nostr_muted:{self.account.id}"
        existing = json.loads(self.db.get_state(mute_key, "[]") or "[]")
        if target_pk not in existing:
            existing.append(target_pk)
        tags = [["p", pk] for pk in existing]
        ev = sign_nostr_event(privkey, kind=10000, content="", tags=tags)
        ok = asyncio.run(self._publish_event(ev))
        if ok:
            self.db.set_state(mute_key, json.dumps(existing))
        return ok

    def health(self) -> dict[str, Any]:
        privkey = self._resolve_privkey()
        pk = self._pubkey_hex(privkey)
        return {
            "account_id": self.account.id,
            "platform": "nostr",
            "ok": bool(privkey and pk),
            "pubkey_prefix": pk[:12] if pk else "",
            "relays": len(self._relays()),
        }
