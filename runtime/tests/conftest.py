"""Shared pytest fixtures for NOT ME v0.2 runtime tests."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from notme.adapters.base import BaseChannelAdapter
from notme.config import (
    AccountConfig,
    EmailNotificationConfig,
    GuardrailSettings,
    LLMSettings,
    NotMeConfig,
    NotificationSettings,
    OwnerSettings,
    RuntimeSettings,
    SignalNotificationConfig,
    WebSettings,
)
from notme.db import NotMeDB
from notme.guardrails import GuardrailEngine
from notme.knowledge import KnowledgeRetriever
from notme.llm.base import LLMResponse
from notme.models import ChannelTier, InboundMessage, OutboundTextOnly, RuntimeMode, TriageResult
from notme.standard import NotMeStandard

REPO_ROOT = Path(__file__).resolve().parents[2]
STANDARD_DIR = REPO_ROOT / "standard"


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


@pytest.fixture
def standard() -> NotMeStandard:
    return NotMeStandard(STANDARD_DIR)


@pytest.fixture
def db() -> NotMeDB:
    inst = NotMeDB(":memory:")
    yield inst
    inst.close()


@pytest.fixture
def sample_config() -> NotMeConfig:
    return NotMeConfig(
        runtime=RuntimeSettings(
            mode=RuntimeMode.SHADOW,
            db_path=":memory:",
            standard_dir=str(STANDARD_DIR),
            sleep_start_hour=None,
            sleep_end_hour=None,
        ),
        owner=OwnerSettings(
            name="Jana",
            name_forms={
                "en": {"NAME": "Jana"},
                "sk": {"NAME": "Jana", "NAME_ACC": "Janu", "NAME_INS": "Janou"},
                "cs": {"NAME": "Jana", "NAME_ACC": "Janu", "NAME_INS": "Janou"},
            },
            default_language="sk",
            signal_handle="@jana.99",
            bio_context="Jana — founder of Acme Security (cybersecurity) & Nomad Guide (residencies/banking).",
            business_topics=["Acme Security pentest/audit inquiries", "Nomad Guide residency & bank services"],
            interest_topics=["privacy, Chat Control, Bitcoin/Monero, travel hacks"],
            allowed_domains=[
                "acmesec.example",
                "nomadguide.example",
                "blog.example",
                "contaminatecensors.org",
                "notme.chat",
            ],
            allowed_contacts=["@jana.99"],
        ),
        llm=LLMSettings(),
        guardrails=GuardrailSettings(),
        notifications=NotificationSettings(
            signal=SignalNotificationConfig(enabled=False),
            email=EmailNotificationConfig(
                enabled=False,
                from_address="notme@example.com",
                to_address="owner@example.com",
                review_url="https://example.com/socials",
            ),
        ),
        web=WebSettings(
            base_path="/socials",
            admin_username="admin",
            cookie_secure=False,
            require_totp=False,
        ),
        accounts=[
            AccountConfig(
                id="x-personal",
                name="Jana (@jana)",
                group="personal",
                platform="x_socialcrabs",
                tier=ChannelTier.TIER_2_READ,
                handle="jana",
            ),
            AccountConfig(
                id="x-security",
                name="Acme Security (@acmesec)",
                group="security",
                platform="x_socialcrabs",
                tier=ChannelTier.TIER_2_READ,
                handle="acmesec",
                char_limit=280,
            ),
            AccountConfig(
                id="fb-nomad",
                name="Nomad Guide FB",
                group="nomad",
                platform="facebook_page",
                tier=ChannelTier.TIER_2_READ,
                handle="nomadguide",
            ),
            AccountConfig(
                id="matrix-meta",
                name="Messenger / IG DM",
                group="personal",
                platform="matrix_meta",
                tier=ChannelTier.TIER_1_PROMISED,
            ),
        ],
    )


@pytest.fixture
def guardrails(sample_config: NotMeConfig, standard: NotMeStandard) -> GuardrailEngine:
    return GuardrailEngine(sample_config, standard)


@pytest.fixture
def retriever(db: NotMeDB) -> KnowledgeRetriever:
    return KnowledgeRetriever(db)
