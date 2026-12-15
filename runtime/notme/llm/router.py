"""Primary + fallback LLM router with daily cost cap, DIEM cooldown, and failover alerts."""

from __future__ import annotations

import logging
import re
import time
from typing import Callable

from ..config import LLMProviderConfig, LLMSettings
from ..db import NotMeDB
from .base import BaseLLMProvider, LLMError, LLMQuotaExceeded, LLMResponse
from .gemini import GeminiProvider
from .openai_compat import OpenAICompatProvider

log = logging.getLogger(__name__)

_CREDIT_OR_RATE_RE = re.compile(
    r"\b(402|429|insufficient|diem|balance|credit|quota|rate\s*limit)\b",
    re.I,
)
_COOLDOWN_SECONDS = 900.0  # 15 minutes before retrying a credit-exhausted provider


def build_provider(cfg: LLMProviderConfig) -> BaseLLMProvider:
    if cfg.provider == "gemini":
        return GeminiProvider(cfg)
    return OpenAICompatProvider(cfg)


class LLMRouter:
    """Tries primary provider first, then falls back cleanly across configured backups.

    If a provider returns HTTP 402/429 or credit/DIEM exhaustion, it enters a
    15-minute cooldown so subsequent requests go straight to the failover provider
    without wasting round-trips, notifies the operator once via `on_failover`,
    and automatically resumes primary once credits reset.
    """

    def __init__(
        self,
        settings: LLMSettings,
        db: NotMeDB,
        *,
        on_failover: Callable[[str, str, str, str], None] | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.on_failover = on_failover
        self.providers: list[BaseLLMProvider] = [build_provider(settings.primary)] + [
            build_provider(fb) for fb in settings.fallbacks
        ]
        self._cooldown_until: dict[str, float] = {}

    def available_providers(self) -> list[BaseLLMProvider]:
        return [p for p in self.providers if p.is_available()]

    def _ordered_candidates(self) -> list[BaseLLMProvider]:
        avail = self.available_providers()
        now = time.monotonic()
        ready = [p for p in avail if self._cooldown_until.get(p.name, 0.0) <= now]
        cooling = [p for p in avail if self._cooldown_until.get(p.name, 0.0) > now]
        return ready + cooling

    def _notify_failover_once(
        self,
        failed_provider: BaseLLMProvider,
        active_provider: BaseLLMProvider,
        reason: str,
    ) -> None:
        """Emit one audit + operator alert per failover episode (no spam)."""
        state_key = f"llm_failover_active:{failed_provider.name}"
        if self.db.get_state(state_key, "") == active_provider.name:
            return
        self.db.set_state(state_key, active_provider.name)
        summary = (
            f"LLM failover: {failed_provider.name} ({failed_provider.model}) → "
            f"{active_provider.name} ({active_provider.model}) | dôvod: {reason[:160]}"
        )
        self.db.log_audit("system", "llm_failover", summary=summary)
        if self.on_failover is not None:
            try:
                self.on_failover(
                    f"{failed_provider.name} ({failed_provider.model})",
                    f"{active_provider.name} ({active_provider.model})",
                    reason[:240],
                    "credit_or_rate",
                )
            except Exception as exc:
                log.warning("Failover notification callback failed: %s", exc)

    def _clear_failover_state(self, provider: BaseLLMProvider) -> None:
        state_key = f"llm_failover_active:{provider.name}"
        if self.db.get_state(state_key, ""):
            self.db.set_state(state_key, "")
            self.db.log_audit(
                "system",
                "llm_primary_recovered",
                summary=f"Primary LLM recovered: {provider.name} ({provider.model})",
            )

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float | None = None,
        max_tokens: int = 1600,
    ) -> LLMResponse:
        used_today = self.db.count_llm_calls_today()
        if used_today >= self.settings.max_calls_per_day:
            raise LLMQuotaExceeded(
                f"Daily LLM call cap reached ({used_today}/{self.settings.max_calls_per_day})"
            )

        candidates = self._ordered_candidates()
        if not candidates:
            raise LLMError("No configured LLM provider has credentials available")

        primary_provider = self.providers[0] if self.providers else None
        temp = self.settings.temperature if temperature is None else temperature
        errors: list[str] = []
        credit_failed_provider: BaseLLMProvider | None = None
        credit_failed_reason: str = ""

        for provider in candidates:
            try:
                resp = provider.complete_json(
                    system_prompt,
                    user_prompt,
                    temperature=temp,
                    max_tokens=max_tokens,
                )
                self._cooldown_until.pop(provider.name, None)
                self.db.record_rate_event("global", "llm_call")

                if primary_provider is not None and provider.name == primary_provider.name:
                    self._clear_failover_state(primary_provider)
                elif credit_failed_provider is not None:
                    self._notify_failover_once(credit_failed_provider, provider, credit_failed_reason)
                return resp
            except Exception as exc:
                err_str = str(exc)
                if _CREDIT_OR_RATE_RE.search(err_str):
                    self._cooldown_until[provider.name] = time.monotonic() + _COOLDOWN_SECONDS
                    if credit_failed_provider is None:
                        credit_failed_provider = provider
                        credit_failed_reason = err_str
                    log.warning(
                        "LLM provider %s (%s) exhausted/rate-limited — cooling down for %ds and failing over: %s",
                        provider.name,
                        provider.model,
                        int(_COOLDOWN_SECONDS),
                        err_str[:200],
                    )
                else:
                    log.warning("LLM provider %s (%s) failed: %s", provider.name, provider.model, err_str[:200])
                errors.append(f"{provider.name}: {err_str}")

        raise LLMError("All LLM providers failed: " + " | ".join(errors))
