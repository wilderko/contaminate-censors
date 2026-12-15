"""Optional read-only credential loader for Postiz PostgreSQL deployments.

Security hardening:
- Passes PostgreSQL password via subprocess `PGPASSWORD` env (never on argv / `ps aux`).
- Passes SQL over stdin with `psql -v iid=...` parameterized literal quoting (`:'iid'`).
- Never logs credentials or raw command arguments on failure.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import subprocess
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class PostizCredentials:
    integration_id: str
    provider: str
    internal_id: str
    token: str
    profile: str = ""


class PostizCredentialLoader:
    """Read-only token resolver for Postiz integrations."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = (database_url or os.environ.get("POSTIZ_DATABASE_URL", "")).strip()
        self._cache: dict[str, PostizCredentials] = {}

    def get(self, integration_id: str) -> PostizCredentials | None:
        if not integration_id:
            return None
        if integration_id in self._cache:
            return self._cache[integration_id]

        env_key = f"NOTME_TOKEN_{integration_id.upper()}"
        if os.environ.get(env_key):
            creds = PostizCredentials(
                integration_id=integration_id,
                provider="env",
                internal_id="",
                token=os.environ[env_key].strip(),
            )
            self._cache[integration_id] = creds
            return creds

        if not self.database_url:
            return None

        # Strict allowlist validation: Postiz integration IDs are alphanumeric CUIDs
        if not integration_id.isalnum() or len(integration_id) > 64:
            raise ValueError(f"Invalid Postiz integration_id format: {integration_id!r}")

        parsed = urlparse(self.database_url)
        env = os.environ.copy()
        if parsed.hostname:
            env["PGHOST"] = parsed.hostname
        if parsed.port:
            env["PGPORT"] = str(parsed.port)
        if parsed.username:
            env["PGUSER"] = unquote(parsed.username)
        if parsed.password:
            env["PGPASSWORD"] = unquote(parsed.password)
        dbname = parsed.path.lstrip("/")
        if dbname:
            env["PGDATABASE"] = dbname

        sql = (
            'SELECT id, "providerIdentifier", "internalId", token, COALESCE(profile, \'\') '
            'FROM "Integration" '
            "WHERE id = :'iid' AND disabled = false AND \"deletedAt\" IS NULL LIMIT 1;\n"
        )
        try:
            proc = subprocess.run(
                ["psql", "-X", "-v", "ON_ERROR_STOP=1", "-v", f"iid={integration_id}", "-At", "-F", "\t"],
                input=sql,
                capture_output=True,
                text=True,
                env=env,
                timeout=10,
            )
        except Exception as exc:
            log.warning("Postiz DB token lookup error for %s: %s", integration_id, type(exc).__name__)
            return None

        if proc.returncode != 0:
            log.warning(
                "Postiz DB token lookup failed for %s (exit=%d): %s",
                integration_id,
                proc.returncode,
                (proc.stderr or "").strip()[:200],
            )
            return None

        out = proc.stdout.strip()
        if not out:
            return None
        parts = out.split("\t")
        if len(parts) < 4:
            return None
        creds = PostizCredentials(
            integration_id=parts[0],
            provider=parts[1],
            internal_id=parts[2],
            token=parts[3],
            profile=parts[4] if len(parts) > 4 else "",
        )
        self._cache[integration_id] = creds
        return creds

    @staticmethod
    def extract_nostr_nsec(token: str) -> str:
        """Decode Nostr nsec from Postiz JWT payload (`{"password": "nsec1..."}`) or raw nsec."""
        raw = (token or "").strip()
        if raw.startswith("nsec1") or (len(raw) == 64 and all(c in "0123456789abcdefABCDEF" for c in raw)):
            return raw
        parts = raw.split(".")
        if len(parts) == 3:
            payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
            payload = json.loads(base64.urlsafe_b64decode(payload_b64).decode("utf-8"))
            pw = str(payload.get("password") or "").strip()
            if pw:
                return pw
        raise ValueError("Could not extract Nostr private key from token")
