"""Independent Google Gemini REST adapter (Text + Vision) via httpx."""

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


class GeminiProvider(BaseAIProvider):
    """Lightweight REST client for Google Gemini API."""

    name = "gemini"

    def __init__(self, config: ProviderEndpointConfig) -> None:
        self.config = config
        self.limiter = SlidingWindowRateLimiter(config.rate_limit_rpm)

    def is_configured(self) -> bool:
        return self.config.enabled and CredentialStore.has_key("gemini")

    async def chat(
        self,
        messages: list[ChatMessage],
        system_prompt: str = "",
        temperature: float = 0.5,
        max_tokens: int = 1024,
        image_bytes: bytes | None = None,
        image_mime: str = "image/png",
    ) -> AIResponse:
        api_key = CredentialStore.get_key("gemini")
        if not api_key:
            raise ProviderAuthError("Gemini API key is not configured.")

        await self.limiter.acquire()

        model = self.config.model or "gemini-2.5-flash"
        base_url = (
            self.config.base_url
            or "https://generativelanguage.googleapis.com/v1beta"
        ).rstrip("/")
        url = f"{base_url}/models/{model}:generateContent"

        contents: list[dict[str, Any]] = []
        for idx, msg in enumerate(messages):
            role = "model" if msg.role == "assistant" else "user"
            parts: list[dict[str, Any]] = [{"text": msg.content}]
            if image_bytes and idx == len(messages) - 1 and role == "user":
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": image_mime,
                            "data": base64.b64encode(image_bytes).decode("ascii"),
                        }
                    }
                )
            contents.append({"role": role, "parts": parts})

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": temperature,
                "maxOutputTokens": max_tokens,
            },
        }
        if system_prompt:
            payload["system_instruction"] = {"parts": [{"text": system_prompt}]}

        last_exc: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            t0 = time.perf_counter()
            try:
                async with httpx.AsyncClient(timeout=self.config.timeout_seconds) as client:
                    resp = await client.post(
                        url,
                        params={"key": api_key},
                        json=payload,
                    )
                latency_ms = (time.perf_counter() - t0) * 1000.0

                if resp.status_code in (401, 403):
                    raise ProviderAuthError(f"Gemini authentication failed ({resp.status_code}).")
                if resp.status_code == 429:
                    raise RateLimitError("Gemini API rate limit exceeded (429).")
                if resp.status_code >= 500:
                    raise ProviderError(f"Gemini server error ({resp.status_code}): {resp.text[:200]}")
                if resp.status_code >= 400:
                    raise ProviderError(f"Gemini request error ({resp.status_code}): {resp.text[:200]}")

                data = resp.json()
                candidates = data.get("candidates") or []
                if not candidates:
                    raise ProviderError("Gemini returned no candidates.")
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts).strip()

                usage = data.get("usageMetadata") or {}
                in_tok = int(usage.get("promptTokenCount", 0))
                out_tok = int(usage.get("candidatesTokenCount", 0))
                cost = (
                    (in_tok / 1000.0) * self.config.cost_per_1k_input_tokens
                    + (out_tok / 1000.0) * self.config.cost_per_1k_output_tokens
                )
                return AIResponse(
                    text=text,
                    provider=self.name,
                    model=model,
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

        raise ProviderError(str(last_exc or "Unknown Gemini error"))
