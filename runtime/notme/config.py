"""Strict configuration schema and loader for the NOT ME v0.2 runtime."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from .models import ChannelTier, RuntimeMode
from .standard import NotMeStandard, TierZeroForbiddenError


class RuntimeSettings(BaseModel):
    mode: RuntimeMode = RuntimeMode.SHADOW
    db_path: str = "/var/lib/notme-agent/notme.db"
    standard_dir: str = "../standard"
    poll_interval_seconds: int = Field(default=180, ge=30, le=86400)
    timezone: str = "Europe/Bratislava"
    sleep_start_hour: int | None = Field(default=23, ge=0, le=23)
    sleep_end_hour: int | None = Field(default=7, ge=0, le=23)
    reply_delay_min_seconds: int = Field(default=5, ge=0, le=300)
    reply_delay_max_seconds: int = Field(default=20, ge=0, le=600)


class OwnerSettings(BaseModel):
    name: str
    name_forms: dict[str, dict[str, str]] = Field(default_factory=dict)
    default_language: str = "sk"
    reply_languages: list[str] = Field(default_factory=list)
    language_fallback_map: dict[str, str] = Field(default_factory=dict)
    signal_handle: str
    public_comment_disclosure_default: bool = False
    public_comment_signature: dict[str, str] = Field(
        default_factory=lambda: {
            "en": "🤖 AI agent (notme.chat)",
            "sk": "🤖 AI agent (notme.chat)",
            "cs": "🤖 AI agent (notme.chat)",
        }
    )
    bio_context: str = ""
    voice_style: str = ""
    business_topics: list[str] = Field(default_factory=list)
    interest_topics: list[str] = Field(default_factory=list)
    allowed_domains: list[str] = Field(
        default_factory=lambda: [
            "contaminatecensors.org",
            "notme.chat",
            "signal.org",
            "signal.me",
        ]
    )
    allowed_contacts: list[str] = Field(default_factory=list)

    def resolve_reply_language(self, detected_lang: str) -> str:
        """Map a detected inbound language to an allowed reply language for this owner."""
        code = (detected_lang or self.default_language or "en").strip().lower()[:2]
        fb_map = {k.strip().lower()[:2]: v.strip().lower()[:2] for k, v in self.language_fallback_map.items() if k and v}
        if code in fb_map:
            code = fb_map[code]
        allowed = [x.strip().lower()[:2] for x in self.reply_languages if x and x.strip()]
        if allowed and code not in allowed:
            if "en" in allowed:
                return "en"
            return (self.default_language or allowed[0]).strip().lower()[:2]
        return code

    def format_language_policy(self, detected_lang: str | None = None) -> str:
        """Human- and LLM-readable instruction describing required reply language."""
        names = {
            "sk": "Slovak (slovenčina)",
            "cs": "Czech (čeština)",
            "en": "English",
            "es": "Spanish (español)",
            "de": "German",
            "fr": "French",
            "pl": "Polish",
            "it": "Italian",
        }
        parts = [
            "ALWAYS reply in the exact language of the incoming comment/message first; "
            "if the incoming message is very short, a bare URL, emoji, or ambiguous, inherit the language of the parent post and conversation history. "
            "Set JSON `language` to the reply language ISO code. "
            "NEVER default to one language when the comment or parent post is in another language!"
        ]
        if detected_lang:
            raw = detected_lang.strip().lower()[:2]
            target = self.resolve_reply_language(raw)
            parts.append(
                f"(Non-binding heuristic hint — override whenever the actual message/parent post is in another language: "
                f"{names.get(raw, raw)} ({raw}) -> {names.get(target, target)} ({target}).)"
            )
        allowed = [x.strip().lower()[:2] for x in self.reply_languages if x and x.strip()]
        if allowed:
            fallback_en = "en" if "en" in allowed else allowed[0]
            parts.append(
                f"Owner ONLY writes in: {', '.join(names.get(a, a) for a in allowed)} "
                f"(for any other incoming language, reply in {names.get(fallback_en, fallback_en)})."
            )
        for src, dst in self.language_fallback_map.items():
            s = src.strip().lower()[:2]
            d = dst.strip().lower()[:2]
            parts.append(
                f"STRICT RULE: NEVER reply in {names.get(s, s)} ({s}) — "
                f"when the incoming message is in {names.get(s, s)}, ALWAYS write draft_reply in {names.get(d, d)} ({d})!"
            )
        return " ".join(parts)


class LLMProviderConfig(BaseModel):
    provider: Literal["gemini", "openai_compat"] = "gemini"
    name: str = ""
    model: str = "gemini-2.5-flash"
    base_url: str = ""
    api_key_env: str = "GEMINI_API_KEY"
    timeout_seconds: int = Field(default=60, ge=5, le=300)
    max_tokens: int = Field(default=2400, ge=256, le=16000)
    reasoning_effort: str = ""  # optional: "low" | "medium" | "high" for reasoning models

    def resolve_api_key(self) -> str:
        return os.environ.get(self.api_key_env, "").strip()


class LLMSettings(BaseModel):
    primary: LLMProviderConfig = Field(default_factory=LLMProviderConfig)
    fallbacks: list[LLMProviderConfig] = Field(default_factory=list)
    max_calls_per_day: int = Field(default=400, ge=1, le=50000)
    temperature: float = Field(default=0.3, ge=0.0, le=1.5)


class GuardrailSettings(BaseModel):
    max_replies_per_account_per_hour: int = Field(default=12, ge=1, le=200)
    max_replies_per_account_per_day: int = Field(default=60, ge=1, le=1000)
    max_blocks_per_account_per_hour: int = Field(default=10, ge=1, le=100)
    min_thread_reply_cooldown_seconds: int = Field(default=120, ge=0, le=86400)
    max_consecutive_agent_replies_per_thread: int = Field(default=6, ge=1, le=50)
    auto_block_vulgar_in_live_mode: bool = True
    escalate_business_to_review: bool = True
    escalate_interests_to_review: bool = True


class KnowledgeSourceConfig(BaseModel):
    id: str
    name: str
    domain_tag: str = "general"
    kind: Literal[
        "wordpress_api",
        "sitemap",
        "markdown_dir",
        "html_link_archive",
        "web_pages",
        "rss_feed",
    ] = "wordpress_api"
    base_url: str = ""
    path: str = ""
    link_regex: str = ""
    urls: list[str] = Field(default_factory=list)
    max_items: int = Field(default=250, ge=1, le=5000)
    priority_topics: list[str] = Field(default_factory=list)


class SignalNotificationConfig(BaseModel):
    """Outbound-only operator alert configuration.

    Structurally restricted to a single `operator_recipient` (the owner's own
    Signal account) — never accepts arbitrary third-party targets.
    """

    enabled: bool = False
    cli_bin: str = "/usr/local/bin/signal-cli"
    bot_account: str = ""
    operator_recipient: str = ""
    run_as_user: str = ""
    timeout_seconds: int = Field(default=45, ge=5, le=180)


class EmailNotificationConfig(BaseModel):
    enabled: bool = False
    from_address: str = "notme-agent@localhost"
    to_address: str = ""
    subject_prefix: str = "[NOT ME]"
    review_url: str = "http://127.0.0.1:8742/socials"


class NotificationSettings(BaseModel):
    signal: SignalNotificationConfig = Field(default_factory=SignalNotificationConfig)
    email: EmailNotificationConfig = Field(default_factory=EmailNotificationConfig)


class WebSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = Field(default=8742, ge=1024, le=65535)
    base_path: str = "/socials"
    admin_username: str = "admin"
    session_ttl_hours: int = Field(default=12, ge=1, le=168)
    require_totp: bool = False
    magic_link_ttl_minutes: int = Field(default=30, ge=5, le=1440)
    cookie_secure: bool = True
    webauthn_rp_id: str = ""
    webauthn_rp_name: str = "NOT ME /socials"
    webauthn_origins: list[str] = Field(default_factory=list)

    @field_validator("base_path")
    @classmethod
    def _clean_base_path(cls, value: str) -> str:
        clean = "/" + value.strip("/") if value.strip("/") else ""
        return clean


class AccountConfig(BaseModel):
    id: str
    name: str
    group: str = "personal"  # personal | business | community | custom
    platform: str  # facebook_page | facebook_cdp | instagram | x_cookie_api | x_socialcrabs | linkedin_cdp | nostr | matrix_meta | wordpress_comments
    tier: ChannelTier = ChannelTier.TIER_2_READ
    enabled: bool = True
    handle: str = ""
    char_limit: int | None = None
    public_comment_signature: dict[str, str] = Field(default_factory=dict)
    signal_handle_override: str = ""
    settings: dict[str, Any] = Field(default_factory=dict)

    @field_validator("platform")
    @classmethod
    def _forbid_tier_zero_platform(cls, value: str) -> str:
        norm = value.strip().lower()
        for banned in ("signal", "simplex", "threema"):
            if banned in norm:
                raise TierZeroForbiddenError(
                    f"Account platform '{value}' is Tier 0 (Sacred) and cannot be configured."
                )
        return norm


class NotMeConfig(BaseModel):
    runtime: RuntimeSettings = Field(default_factory=RuntimeSettings)
    owner: OwnerSettings
    llm: LLMSettings = Field(default_factory=LLMSettings)
    guardrails: GuardrailSettings = Field(default_factory=GuardrailSettings)
    knowledge_sources: list[KnowledgeSourceConfig] = Field(default_factory=list)
    notifications: NotificationSettings = Field(default_factory=NotificationSettings)
    web: WebSettings = Field(default_factory=WebSettings)
    accounts: list[AccountConfig] = Field(default_factory=list)

    # Populated at load time (not serialized)
    config_dir: Path = Field(default_factory=Path.cwd, exclude=True)

    @model_validator(mode="after")
    def _validate_accounts_against_standard(self) -> "NotMeConfig":
        seen_ids: set[str] = set()
        for acc in self.accounts:
            if acc.id in seen_ids:
                raise ValueError(f"Duplicate account id in config: {acc.id}")
            seen_ids.add(acc.id)
        return self

    def resolve_standard(self) -> NotMeStandard:
        std_path = Path(self.runtime.standard_dir)
        if not std_path.is_absolute():
            std_path = (self.config_dir / std_path).resolve()
        std = NotMeStandard(std_path)
        for acc in self.accounts:
            std.assert_not_tier_zero(acc.platform)
        return std

    def get_account(self, account_id: str) -> AccountConfig | None:
        for acc in self.accounts:
            if acc.id == account_id:
                return acc
        return None


def load_config(path: str | Path | None = None) -> NotMeConfig:
    """Load and strictly validate a YAML configuration file."""
    cfg_path_str = str(path or os.environ.get("NOTME_CONFIG", "")).strip()
    if not cfg_path_str:
        raise FileNotFoundError(
            "No config file specified. Pass --config or set NOTME_CONFIG."
        )
    cfg_path = Path(cfg_path_str).expanduser().resolve()
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Config file not found: {cfg_path}")

    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    cfg = NotMeConfig.model_validate(raw)
    cfg.config_dir = cfg_path.parent
    # Validate standard directory & Tier 0 exclusion immediately at startup
    cfg.resolve_standard()
    return cfg
