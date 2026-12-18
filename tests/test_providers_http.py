"""Tests for GeminiProvider and OpenAICompatibleProvider HTTP error/success handling."""

from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from config.settings import CredentialStore, ProviderEndpointConfig
from core.models import ChatMessage
from providers.base import ProviderAuthError, RateLimitError
from providers.gemini.adapter import GeminiProvider
from providers.openai.adapter import OpenAICompatibleProvider


@pytest.mark.asyncio
async def test_gemini_adapter_response_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setattr(CredentialStore, "get_key", staticmethod(lambda p: "test-gemini-key" if p == "gemini" else ""))
    cfg = ProviderEndpointConfig(enabled=True, model="gemini-2.5-flash", max_retries=0)
    prov = GeminiProvider(cfg)

    ok_resp = httpx.Response(
        200,
        json={
            "candidates": [{"content": {"parts": [{"text": "Namaste Madhav!"}]}}],
            "usageMetadata": {"promptTokenCount": 12, "candidatesTokenCount": 6},
        },
    )
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post = AsyncMock(return_value=ok_resp)

    with patch("providers.gemini.adapter.httpx.AsyncClient", return_value=mock_client):
        res = await prov.chat([ChatMessage(role="user", content="Hi")])
    assert res.text == "Namaste Madhav!"
    assert res.input_tokens == 12
    assert res.output_tokens == 6

    mock_client.post = AsyncMock(return_value=httpx.Response(429, text="rate limited"))
    with patch("providers.gemini.adapter.httpx.AsyncClient", return_value=mock_client):
        with pytest.raises(RateLimitError):
            await prov.chat([ChatMessage(role="user", content="Hi")])


@pytest.mark.asyncio
async def test_openai_compatible_adapter(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(CredentialStore, "get_key", staticmethod(lambda p: "test-groq-key" if p == "groq" else ""))
    cfg = ProviderEndpointConfig(
        enabled=True,
        model="llama-3.3-70b-versatile",
        base_url="https://api.groq.com/openai/v1",
        max_retries=0,
    )
    prov = OpenAICompatibleProvider("groq", cfg, requires_api_key=True)

    ok_resp = httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": "Hello Madhav from Groq"}}],
            "usage": {"prompt_tokens": 15, "completion_tokens": 8},
        },
    )
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.post = AsyncMock(return_value=ok_resp)

    with patch("providers.openai.adapter.httpx.AsyncClient", return_value=mock_client):
        res = await prov.chat([ChatMessage(role="user", content="Hi")])
    assert res.text == "Hello Madhav from Groq"
    assert res.provider == "groq"

    mock_client.post = AsyncMock(return_value=httpx.Response(401, text="bad key"))
    with patch("providers.openai.adapter.httpx.AsyncClient", return_value=mock_client):
        with pytest.raises(ProviderAuthError):
            await prov.chat([ChatMessage(role="user", content="Hi")])
