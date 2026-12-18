"""Tests for AIRouter, fallback, rate limiting, and usage recording."""

from pathlib import Path

import pytest

from config.settings import MeeranviSettings
from core.models import AIResponse, ChatMessage, TaskCategory
from database.sqlite_store import SQLiteStore
from providers.base import BaseAIProvider, ProviderError, RateLimitError, SlidingWindowRateLimiter
from services.ai.router import AIRouter, NoConfiguredProviderError


class _FakeProvider(BaseAIProvider):
    def __init__(self, name: str, configured: bool = True, fail: bool = False) -> None:
        self.name = name
        self._configured = configured
        self._fail = fail

    def is_configured(self) -> bool:
        return self._configured

    async def chat(
        self,
        messages: list[ChatMessage],
        system_prompt: str = "",
        temperature: float = 0.5,
        max_tokens: int = 1024,
        image_bytes: bytes | None = None,
        image_mime: str = "image/png",
    ) -> AIResponse:
        if self._fail:
            raise ProviderError(f"{self.name} simulated failure")
        return AIResponse(
            text=f"Reply from {self.name}",
            provider=self.name,
            model="test-model",
            input_tokens=10,
            output_tokens=20,
            estimated_cost_usd=0.001,
            latency_ms=15.0,
        )


@pytest.mark.asyncio
async def test_ai_router_fallback_and_rate_limiter(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "router.db")
    settings = MeeranviSettings()
    router = AIRouter(settings, store)

    # Clear real adapters with unconfigured fakes first
    router.providers = {
        "gemini": _FakeProvider("gemini", configured=False),
        "groq": _FakeProvider("groq", configured=False),
    }
    with pytest.raises(NoConfiguredProviderError):
        await router.complete([ChatMessage(role="user", content="Hi")])

    # Test automatic fallback from failing primary to healthy fallback
    router.providers = {
        "gemini": _FakeProvider("gemini", configured=True, fail=True),
        "groq": _FakeProvider("groq", configured=True, fail=False),
    }
    resp = await router.complete([ChatMessage(role="user", content="Hi")], task=TaskCategory.CHAT)
    assert resp.provider == "groq"
    assert resp.text == "Reply from groq"

    usage = store.get_usage_summary()
    by_name = {u.provider: u for u in usage}
    assert by_name["gemini"].failures == 1
    assert by_name["groq"].requests == 1

    # Rate limiter enforcement
    limiter = SlidingWindowRateLimiter(max_requests_per_minute=2)
    await limiter.acquire()
    await limiter.acquire()
    with pytest.raises(RateLimitError):
        await limiter.acquire()

    store.close()
