"""Core domain models for the NOT ME v0.2 runtime.

Security invariants encoded in types:
- Tier 0 messengers (Signal, SimpleX, Threema) have no valid ChannelTier value.
- OutboundTextOnly structurally forbids media, images, audio, video, or files.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def utcnow_iso() -> str:
    return utcnow().isoformat()


class ChannelTier(int, Enum):
    """Permitted agent channel tiers. Tier 0 (Sacred) is structurally excluded."""

    TIER_2_READ = 2
    TIER_1_PROMISED = 1


class MessageKind(str, Enum):
    COMMENT = "comment"
    DM = "dm"


class RuntimeMode(str, Enum):
    SHADOW = "shadow"
    LIVE = "live"


class TriageAction(str, Enum):
    AUTO_REPLY = "auto_reply"
    REVIEW_QUEUE = "review_queue"
    URGENT_SIGNAL = "urgent_signal"
    BLOCK_USER = "block_user"
    IGNORE = "ignore"


class ItemStatus(str, Enum):
    PENDING_REVIEW = "pending_review"
    SHADOW_AUTO_REPLY = "shadow_auto_reply"
    SHADOW_BLOCK = "shadow_block"
    SENT_AUTO = "sent_auto"
    SENT_APPROVED = "sent_approved"
    BLOCKED_AUTO = "blocked_auto"
    BLOCKED_APPROVED = "blocked_approved"
    DISMISSED = "dismissed"
    URGENT_OPEN = "urgent_open"
    FAILED = "failed"


class TriageCategory(str, Enum):
    ROUTINE = "routine"
    FAQ_KNOWLEDGE_BASE = "faq_knowledge_base"
    FAQ_IT_SECURITY = "faq_it_security"
    FAQ_RESIDENCY_BANKING = "faq_residency_banking"
    BUSINESS_LEAD = "business_lead"
    PERSONAL_INTEREST = "personal_interest"
    URGENT_CRISIS = "urgent_crisis"
    URGENT_BUSINESS = "urgent_business"
    VULGAR_HATE = "vulgar_hate"
    BOT_QUESTION = "bot_question"
    PROMPT_INJECTION = "prompt_injection"
    SPAM_NOISE = "spam_noise"
    OTHER_ESCALATE = "other_escalate"


class ThreadTurn(BaseModel):
    sender: str
    text: str
    is_from_owner: bool = False
    timestamp: str = ""


class InboundMessage(BaseModel):
    """Normalized incoming comment or DM from a Tier 2 or Tier 1 channel."""

    account_id: str
    account_name: str = ""
    account_group: str = "personal"
    platform: str
    tier: ChannelTier = ChannelTier.TIER_2_READ
    kind: MessageKind
    external_id: str
    thread_id: str
    author_id: str
    author_handle: str = ""
    author_name: str = ""
    text: str
    parent_post_id: str = ""
    parent_post_text: str = ""
    parent_post_url: str = ""
    permalink: str = ""
    language: str = ""
    timestamp: str = Field(default_factory=utcnow_iso)
    thread_history: list[ThreadTurn] = Field(default_factory=list)
    meta: dict[str, Any] = Field(default_factory=dict)


class OutboundTextOnly(BaseModel):
    """Text-only outbound message enforcing the `no-media` guardrail structurally.

    extra='forbid' guarantees no media/attachment/file parameter can ever be
    smuggled onto an outbound send payload.
    """

    model_config = ConfigDict(extra="forbid")

    text: str

    @field_validator("text")
    @classmethod
    def _validate_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Outbound text cannot be empty")
        return cleaned


class GuardrailVerdict(BaseModel):
    allowed: bool = True
    forced_action: TriageAction | None = None
    forced_category: TriageCategory | None = None
    forced_reply: str = ""
    reasons: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)


class KnowledgeChunk(BaseModel):
    doc_id: int
    source_id: str
    domain_tag: str
    title: str
    url: str
    snippet: str
    score: float = 0.0
    published_at: str = ""


class LearningRule(BaseModel):
    id: int | None = None
    scope_account: str = "*"  # "*" or specific account_id or group name
    scope_topic: str = "*"
    condition_summary: str
    instruction: str
    example_input: str = ""
    example_output: str = ""
    enabled: bool = True
    created_at: str = Field(default_factory=utcnow_iso)


class TriageResult(BaseModel):
    action: TriageAction
    category: TriageCategory
    language: str = "sk"
    priority: int = 2  # 1=urgent, 2=high/review, 3=normal, 4=low
    draft_reply: str = ""
    rationale: str = ""
    kb_citations: list[dict[str, str]] = Field(default_factory=list)
    applied_rule_ids: list[int] = Field(default_factory=list)
    vulgar_abuse: bool = False
    urgent_reason: str = ""
    disclosure_applied: bool = False
    guardrail_notes: list[str] = Field(default_factory=list)
    llm_provider: str = ""
    llm_model: str = ""
