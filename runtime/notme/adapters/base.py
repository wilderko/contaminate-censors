"""Base adapter interface & registry.

STRUCTURAL SECURITY GUARANTEE (never-tier-zero):
No adapter exists for Signal, SimpleX, or Threema, and BaseChannelAdapter.__init__
verifies every configured platform against standard/tiers.json.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..config import AccountConfig
from ..db import NotMeDB
from ..models import InboundMessage, OutboundTextOnly
from ..standard import NotMeStandard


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
        self.last_error: str = ""

    @abstractmethod
    def poll(self) -> list[InboundMessage]:
        """Fetch recent unread/unprocessed comments and/or DMs."""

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
