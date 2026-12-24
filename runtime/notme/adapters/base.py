"""Base adapter interface & registry.

STRUCTURAL SECURITY GUARANTEE (never-tier-zero):
No adapter exists for Signal, SimpleX, or Threema, and BaseChannelAdapter.__init__
verifies every configured platform against standard/tiers.json.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import re
import socket
from typing import Any
from urllib.parse import urlparse

from ..config import AccountConfig
from ..db import NotMeDB
from ..models import InboundMessage, OutboundTextOnly
from ..standard import NotMeStandard

_SECRET_QS_RE = re.compile(r"(access_token|api_key|token|password|secret)=([^&\s\"']+)", re.I)


def sanitize_error_text(text: str, max_len: int = 240) -> str:
    cleaned = _SECRET_QS_RE.sub(r"\1=[REDACTED]", str(text or "")).strip()
    return cleaned[:max_len]


def check_proxy_reachable(proxy_url: str, timeout: float = 2.5) -> tuple[bool, str]:
    """Fast TCP probe to detect an offline client-side SOCKS/HTTP proxy before 60s timeouts."""
    raw = (proxy_url or "").strip()
    if not raw:
        return True, ""
    parsed = urlparse(raw if "://" in raw else f"socks5://{raw}")
    host = parsed.hostname or ""
    port = parsed.port
    if not host or not port:
        return True, ""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, ""
    except OSError as exc:
        return False, f"proxy {host}:{port} unreachable ({exc})"


class BaseChannelAdapter(ABC):
    """Abstract interface for a Tier 2 (or optional Tier 1) channel adapter."""

    def __init__(
        self,
        account: AccountConfig,
        db: NotMeDB,
        standard: NotMeStandard,
    ) -> None:
        # Structural Tier-0 exclusion enforced on every single adapter instance
        standard.assert_not_tier_zero(account.platform)
        self.account = account
        self.db = db
        self.standard = standard
        self.runtime_settings: Any | None = None
        self.last_error: str = ""
        self.last_poll_skipped: bool = False
        self.last_skip_reason: str = ""

    def _clear_error(self) -> None:
        self.last_error = ""
        self.last_poll_skipped = False
        self.last_skip_reason = ""

    def _record_error(self, message: str) -> None:
        self.last_error = sanitize_error_text(message)

    def _mark_skipped(self, reason: str) -> None:
        self.last_poll_skipped = True
        self.last_skip_reason = str(reason or "").strip()[:180]

    @abstractmethod
    def poll(self) -> list[InboundMessage]:
        """Fetch recent unread/unprocessed comments and/or DMs."""

    def poll_forced(self) -> list[InboundMessage]:
        """Run an immediate poll bypassing per-account pacing/cooldown (used by manual triggers)."""
        return self.poll()

    @abstractmethod
    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        """Send a strictly text-only reply to an inbound comment or DM."""

    @abstractmethod
    def block_user(self, msg: InboundMessage) -> bool:
        """Block/mute an abusive user (and hide their comment where supported)."""

    def health(self) -> dict[str, Any]:
        return {
            "account_id": self.account.id,
            "platform": self.account.platform,
            "enabled": self.account.enabled,
            "ok": True,
        }
