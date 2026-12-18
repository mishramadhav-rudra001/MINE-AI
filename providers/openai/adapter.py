"""Independent OpenAI-compatible REST adapter via httpx (OpenAI, Groq, OpenRouter, Ollama)."""

from __future__ import annotations

import asyncio
import base64
import time
from typing import Any

import httpx

from config.settings import CredentialStore, ProviderEndpointConfig
from core.models import AIResponse, ChatMessage
from providers.base import (
    BaseAIProvider,
    ProviderAuthError,
    ProviderError,
    RateLimitError,
    SlidingWindowRateLimiter,
)


class OpenAICompatibleProvider(BaseAIProvider):
    """Unified lightweight REST client for OpenAI, Groq, OpenRouter, and Ollama."""

    def __init__(
        self,
        name: str,
        config: ProviderEndpointConfig,
        requires_api_key: bool = True,
    ) -> None:
        self.name = name
        self.config = config
        self.requires_api_key = requires_api_key
        self.limiter = SlidingWindowRateLimiter(config.rate_limit_rpm)

    def is_configured(self) -> bool:
        if not self.config.enabled:
            return False
        if not self.requires_api_key:
            return bool(self.config.base_url)
        return CredentialStore.has_key(self.name)

    async def chat(
        self,
        messages: list[ChatMessage],
        system_prompt: str = "",
        temperature: float = 0.5,
        max_tokens: int = 1024,
        image_bytes: bytes | None = None,
        image_mime: str = "image/png",
    ) -> AIResponse:
        api_key = CredentialStore.get_key(self.name) if self.requires_api_key else "ollama"
        if self.requires_api_key and not api_key:
            raise ProviderAuthError(f"{self.name} API key is not configured.")

        await self.limiter.acquire()

        base_url = self.config.base_url.rstrip("/")
        if self.name == "ollama" and not base_url.endswith("/v1"):
            endpoint = f"{base_url}/v1/chat/completions"
        else:
            endpoint = f"{base_url}/chat/completions"

        formatted: list[dict[str, Any]] = []
        if system_prompt:
            formatted.append({"role": "system", "content": system_prompt})

        for idx, msg in enumerate(messages):
            role = msg.role if msg.role in ("user", "assistant", "system") else "user"
            if image_bytes and idx == len(messages) - 1 and role == "user":
                b64 = base64.b64encode(image_bytes).decode("ascii")
                formatted.append(
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": msg.content},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:{image_mime};base64,{b64}"},
                            },
                        ],
                    }
                )
            else:
                formatted.append({"role": role, "content": msg.content})

        headers: dict[str, str] = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        if self.name == "openrouter":
            headers["HTTP-Referer"] = "https://meeranvi.local"
            headers["X-Title"] = "MEERANVI AI"

        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": formatted,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        last_exc: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            t0 = time.perf_counter()
            try:
                async with httpx.AsyncClient(timeout=self.config.timeout_seconds) as client:
                    resp = await client.post(endpoint, headers=headers, json=payload)
                latency_ms = (time.perf_counter() - t0) * 1000.0

                if resp.status_code in (401, 403):
                    raise ProviderAuthError(f"{self.name} auth failed ({resp.status_code}).")
                if resp.status_code == 429:
                    raise RateLimitError(f"{self.name} rate limit exceeded (429).")
                if resp.status_code >= 500:
                    raise ProviderError(
                        f"{self.name} server error ({resp.status_code}): {resp.text[:200]}"
                    )
                if resp.status_code >= 400:
                    raise ProviderError(
                        f"{self.name} request error ({resp.status_code}): {resp.text[:200]}"
                    )

                data = resp.json()
                choices = data.get("choices") or []
                if not choices:
                    raise ProviderError(f"{self.name} returned no choices.")
                text = (choices[0].get("message", {}).get("content") or "").strip()

                usage = data.get("usage") or {}
                in_tok = int(usage.get("prompt_tokens", 0))
                out_tok = int(usage.get("completion_tokens", 0))
                cost = (
                    (in_tok / 1000.0) * self.config.cost_per_1k_input_tokens
                    + (out_tok / 1000.0) * self.config.cost_per_1k_output_tokens
                )
                return AIResponse(
                    text=text,
                    provider=self.name,
                    model=self.config.model,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    estimated_cost_usd=cost,
                    latency_ms=latency_ms,
                )
            except (ProviderAuthError, RateLimitError):
                raise
            except (httpx.TimeoutException, httpx.TransportError, ProviderError) as exc:
                last_exc = exc
                if attempt < self.config.max_retries:
                    await asyncio.sleep(0.6 * (2**attempt))
                    continue
                raise ProviderError(str(exc)) from exc

        raise ProviderError(str(last_exc or f"Unknown {self.name} error"))
