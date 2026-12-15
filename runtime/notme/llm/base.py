"""Base interfaces and defensive JSON extraction for LLM providers."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


class LLMError(RuntimeError):
    """Raised when an LLM call fails."""


class LLMQuotaExceeded(LLMError):
    """Raised when the daily LLM call cap is reached."""


@dataclass(frozen=True)
class LLMResponse:
    content: str
    provider: str
    model: str
    parsed: dict[str, Any]


def parse_json_payload(raw_text: str) -> dict[str, Any]:
    """Extract a JSON object defensively from model output."""
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("Empty LLM response")

    # Strip optional markdown code fences
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.S | re.I)
    if fence:
        text = fence.group(1).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise
        data = json.loads(match.group(0))

    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object from LLM, got {type(data).__name__}")
    return data


class BaseLLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if credentials/config for this provider are present."""

    @abstractmethod
    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.3,
        max_tokens: int = 1600,
    ) -> LLMResponse:
        """Execute a completion expecting a strict JSON object response."""
