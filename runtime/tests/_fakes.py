"""Shared test doubles for NOT ME v0.2 unit and security tests."""

from __future__ import annotations

from typing import Any

from notme.adapters.base import BaseChannelAdapter
from notme.config import AccountConfig
from notme.db import NotMeDB
from notme.llm.base import LLMResponse
from notme.models import InboundMessage, OutboundTextOnly, TriageResult
from notme.standard import NotMeStandard


class FakeLLMRouter:
    """Deterministic stub LLM router for testing without network access."""

    def __init__(self, responses: list[dict[str, Any]] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls: list[tuple[str, str]] = []

    def available_providers(self):
        return []

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float | None = None,
        max_tokens: int = 1600,
    ) -> LLMResponse:
        self.calls.append((system_prompt, user_prompt))
        payload = self.responses.pop(0) if self.responses else {
            "action": "auto_reply",
            "category": "routine",
            "language": "sk",
            "priority": 3,
            "draft_reply": "Vďaka za správu! Rád pomôžem.",
            "rationale": "Bežná správa.",
            "used_kb_urls": [],
            "vulgar_abuse": False,
            "urgent_reason": "",
        }
        return LLMResponse(content="{}", provider="fake", model="fake-1", parsed=payload)


class FakeAdapter(BaseChannelAdapter):
    """In-memory channel adapter capturing replies and blocks."""

    def __init__(self, account: AccountConfig, db: NotMeDB, standard: NotMeStandard) -> None:
        super().__init__(account, db, standard)
        self.polled: list[InboundMessage] = []
        self.sent_replies: list[tuple[InboundMessage, OutboundTextOnly]] = []
        self.blocked_users: list[InboundMessage] = []

    def poll(self) -> list[InboundMessage]:
        return list(self.polled)

    def send_reply(self, msg: InboundMessage, payload: OutboundTextOnly) -> bool:
        self.sent_replies.append((msg, payload))
        return True

    def block_user(self, msg: InboundMessage) -> bool:
        self.blocked_users.append(msg)
        return True


class FakeSignalNotifier:
    def __init__(self) -> None:
        self.alerts: list[dict[str, Any]] = []

    def send_urgent_alert(self, *, item_id: int, msg: InboundMessage, triage: TriageResult) -> bool:
        self.alerts.append({"item_id": item_id, "msg": msg, "triage": triage})
        return True

    def send_operator_text(self, message: str) -> bool:
        self.alerts.append({"text": message})
        return True
