"""Base interfaces, rate limiting, and retry utilities for independent providers."""

from __future__ import annotations

import asyncio
import time
from abc import ABC, abstractmethod
from collections import deque
from typing import Any, Callable

from core.models import AIResponse, ChatMessage


class ProviderError(Exception):
    """Base error raised by a provider adapter."""


class ProviderAuthError(ProviderError):
    """Raised when API key is missing or rejected."""


class RateLimitError(ProviderError):
    """Raised when a provider rate limit is hit."""


class SlidingWindowRateLimiter:
    """Async-safe sliding 60-second window rate limiter per provider."""

    def __init__(self, max_requests_per_minute: int = 30) -> None:
        self.max_rpm = max(1, max_requests_per_minute)
        self._timestamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            while self._timestamps and now - self._timestamps[0] >= 60.0:
                self._timestamps.popleft()
            if len(self._timestamps) >= self.max_rpm:
                wait_for = 60.0 - (now - self._timestamps[0])
                if wait_for > 0:
                    raise RateLimitError(
                        f"Local RPM limit ({self.max_rpm}/min) reached; retry in {wait_for:.1f}s."
                    )
            self._timestamps.append(now)


class BaseAIProvider(ABC):
    """Abstract interface for LLM & Vision reasoning providers."""

    name: str = "base"

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if the provider has credentials/endpoint ready."""

    @abstractmethod
    async def chat(
        self,
        messages: list[ChatMessage],
        system_prompt: str = "",
        temperature: float = 0.5,
        max_tokens: int = 1024,
        image_bytes: bytes | None = None,
        image_mime: str = "image/png",
    ) -> AIResponse:
        """Execute a chat or multimodal completion request."""


class BaseSTTProvider(ABC):
    """Abstract interface for Speech-to-Text providers."""

    name: str = "base_stt"

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if this STT provider is ready."""

    @abstractmethod
    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = 16000,
        language: str = "en-IN",
    ) -> str:
        """Transcribe raw 16-bit PCM mono audio into text."""


class BaseTTSProvider(ABC):
    """Abstract interface for Text-to-Speech providers."""

    name: str = "base_tts"

    @abstractmethod
    def is_configured(self) -> bool:
        """Return True if this TTS provider is ready."""

    @abstractmethod
    async def speak(
        self,
        text: str,
        on_level: Callable[[float], None] | None = None,
        stop_event: Any = None,
    ) -> None:
        """Synthesize and play speech, supporting interruption via stop_event."""

    @abstractmethod
    async def list_voices(self) -> list[dict[str, str]]:
        """Return available voices for UI selection."""


class BaseSearchProvider(ABC):
    """Abstract interface for web search providers."""

    name: str = "base_search"

    @abstractmethod
    async def search(self, query: str, max_results: int = 5) -> list[dict[str, str]]:
        """Return a list of {title, url, snippet} results."""
