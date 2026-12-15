"""OpenAI-compatible provider (Venice AI E2EE, Ollama local/cloud, OpenAI, vLLM)."""

from __future__ import annotations

from urllib.parse import urlparse

import httpx

from ..config import LLMProviderConfig
from .base import BaseLLMProvider, LLMError, LLMResponse, parse_json_payload


class OpenAICompatProvider(BaseLLMProvider):
    def __init__(self, cfg: LLMProviderConfig) -> None:
        self.cfg = cfg
        self.name = cfg.name or "openai_compat"
        self.model = cfg.model
        self.base_url = (cfg.base_url or "https://api.openai.com/v1").rstrip("/")
        self._supports_response_format = True

    def _is_local(self) -> bool:
        host = (urlparse(self.base_url).hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def is_available(self) -> bool:
        if self._is_local():
            return True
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
        if not api_key and not self._is_local():
            raise LLMError(f"API key missing in env var {self.cfg.api_key_env} for {self.name}")

        url = f"{self.base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        effective_max_tokens = max(max_tokens, int(self.cfg.max_tokens or 2400))
        payload: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
        }
        if self.cfg.reasoning_effort:
            payload["reasoning_effort"] = self.cfg.reasoning_effort
        if self._supports_response_format:
            payload["response_format"] = {"type": "json_object"}

        try:
            with httpx.Client(timeout=float(self.cfg.timeout_seconds)) as client:
                resp = client.post(url, headers=headers, json=payload)
                if resp.status_code == 400 and "response_format" in resp.text and self._supports_response_format:
                    # Remember endpoint doesn't accept response_format to avoid extra round-trip
                    self._supports_response_format = False
                    payload.pop("response_format", None)
                    resp = client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
        except Exception as exc:
            raise LLMError(f"Provider {self.name} request failed: {exc}") from exc

        choices = body.get("choices") or []
        if not choices:
            raise LLMError(f"Provider {self.name} returned no choices")
        msg = choices[0].get("message") or {}
        content = (msg.get("content") or "").strip()
        if not content:
            for alt_key in ("reasoning", "reasoning_content", "thinking"):
                if msg.get(alt_key):
                    content = str(msg[alt_key]).strip()
                    break
        if not content:
            raise LLMError(f"Provider {self.name} returned empty message content")

        parsed = parse_json_payload(content)
        return LLMResponse(content=content, provider=self.name, model=self.model, parsed=parsed)
