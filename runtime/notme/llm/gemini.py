"""Google Gemini REST API provider."""

from __future__ import annotations

import httpx

from ..config import LLMProviderConfig
from .base import BaseLLMProvider, LLMError, LLMResponse, parse_json_payload

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(BaseLLMProvider):
    def __init__(self, cfg: LLMProviderConfig) -> None:
        self.cfg = cfg
        self.name = cfg.name or "gemini"
        self.model = cfg.model or "gemini-2.5-flash"

    def is_available(self) -> bool:
        return bool(self.cfg.resolve_api_key())

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        temperature: float = 0.3,
        max_tokens: int = 1600,
    ) -> LLMResponse:
        api_key = self.cfg.resolve_api_key()
        if not api_key:
            raise LLMError(f"Gemini API key missing in env var {self.cfg.api_key_env}")

        base = (self.cfg.base_url or GEMINI_API_BASE).rstrip("/")
        url = f"{base}/models/{self.model}:generateContent"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
                "responseMimeType": "application/json",
            },
        }
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        try:
            with httpx.Client(timeout=float(self.cfg.timeout_seconds)) as client:
                resp = client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
        except Exception as exc:
            raise LLMError(f"Gemini request failed: {exc}") from exc

        candidates = body.get("candidates") or []
        if not candidates:
            raise LLMError(f"Gemini returned no candidates: {body.get('promptFeedback')}")
        parts = candidates[0].get("content", {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not text:
            raise LLMError("Gemini returned empty text")

        parsed = parse_json_payload(text)
        return LLMResponse(content=text, provider=self.name, model=self.model, parsed=parsed)
