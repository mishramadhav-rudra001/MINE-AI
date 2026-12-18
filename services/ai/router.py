"""Intelligent multi-provider AI Router with fallback, rate-limiting, and usage tracking."""

from __future__ import annotations

import logging
from typing import Iterable

from config.settings import MeeranviSettings, ProviderEndpointConfig
from core.models import AIResponse, ChatMessage, TaskCategory
from database.sqlite_store import SQLiteStore
from providers.base import BaseAIProvider, ProviderError
from providers.gemini.adapter import GeminiProvider
from providers.openai.adapter import OpenAICompatibleProvider
from providers.search.adapter import DuckDuckGoSearchProvider, TavilySearchProvider

logger = logging.getLogger("meeranvi.ai.router")

VISION_CAPABLE = {"gemini", "openai", "openrouter", "ollama"}


class NoConfiguredProviderError(ProviderError):
    """Raised when no AI provider is enabled/configured with credentials."""


class AIRouter:
    """Distributes AI, Vision, Search, and Translation tasks across independent providers."""

    def __init__(self, settings: MeeranviSettings, store: SQLiteStore) -> None:
        self.settings = settings
        self.store = store
        self.providers: dict[str, BaseAIProvider] = {}
        self.ddg_search = DuckDuckGoSearchProvider()
        self.tavily_search = TavilySearchProvider()
        self.reload_providers()

    def reload_providers(self) -> None:
        self.providers = {}
        for name, cfg in self.settings.ai_providers.items():
            self.providers[name] = self._build_provider(name, cfg)

    @staticmethod
    def _build_provider(name: str, cfg: ProviderEndpointConfig) -> BaseAIProvider:
        if name == "gemini":
            return GeminiProvider(cfg)
        requires_key = name != "ollama"
        return OpenAICompatibleProvider(name=name, config=cfg, requires_api_key=requires_key)

    def get_configured_providers(self, task: TaskCategory = TaskCategory.CHAT) -> list[str]:
        candidates = []
        for name, adapter in self.providers.items():
            if task == TaskCategory.VISION and name not in VISION_CAPABLE:
                continue
            if adapter.is_configured():
                candidates.append(name)
        return candidates

    def _ordered_candidates(
        self,
        task: TaskCategory,
        preferred_provider: str | None = None,
    ) -> list[str]:
        primary = preferred_provider or (
            self.settings.default_vision_provider
            if task == TaskCategory.VISION
            else self.settings.default_ai_provider
        )
        raw_order: list[str] = [primary, *self.settings.fallback_ai_providers]
        for name in self.providers:
            if name not in raw_order:
                raw_order.append(name)

        seen: set[str] = set()
        ordered: list[str] = []
        for name in raw_order:
            if name in seen:
                continue
            seen.add(name)
            adapter = self.providers.get(name)
            if not adapter:
                continue
            if task == TaskCategory.VISION and name not in VISION_CAPABLE:
                continue
            if adapter.is_configured():
                ordered.append(name)
        return ordered

    async def complete(
        self,
        messages: list[ChatMessage],
        system_prompt: str = "",
        task: TaskCategory = TaskCategory.CHAT,
        preferred_provider: str | None = None,
        temperature: float = 0.5,
        max_tokens: int = 1024,
        image_bytes: bytes | None = None,
        image_mime: str = "image/png",
    ) -> AIResponse:
        candidates = self._ordered_candidates(task, preferred_provider)
        if not candidates:
            raise NoConfiguredProviderError(
                "No AI provider is configured yet. Add a free Gemini, Groq, or OpenRouter API key in Settings -> Providers."
            )

        errors: list[str] = []
        for name in candidates:
            adapter = self.providers[name]
            cfg = self.settings.ai_providers[name]
            try:
                response = await adapter.chat(
                    messages=messages,
                    system_prompt=system_prompt,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                )
                self.store.record_api_usage(
                    provider=response.provider,
                    model=response.model,
                    task_type=task.value,
                    input_tokens=response.input_tokens,
                    output_tokens=response.output_tokens,
                    cost_usd=response.estimated_cost_usd,
                    latency_ms=response.latency_ms,
                    success=True,
                )
                return response
            except Exception as exc:
                logger.warning("Provider '%s' failed for %s: %s", name, task.value, exc)
                errors.append(f"{name}: {exc}")
                self.store.record_api_usage(
                    provider=name,
                    model=cfg.model,
                    task_type=task.value,
                    success=False,
                    error_msg=str(exc),
                )

        raise ProviderError("All configured AI providers failed: " + " | ".join(errors))

    async def search_web(self, query: str, max_results: int = 5) -> list[dict[str, str]]:
        preferred = self.settings.default_search_provider
        providers: Iterable[tuple[str, object]] = (
            [("tavily", self.tavily_search), ("duckduckgo", self.ddg_search)]
            if preferred == "tavily"
            else [("duckduckgo", self.ddg_search), ("tavily", self.tavily_search)]
        )
        errors: list[str] = []
        for name, prov in providers:
            try:
                results = await prov.search(query, max_results=max_results)  # type: ignore[attr-defined]
                self.store.record_api_usage(
                    provider=name,
                    model="web_search",
                    task_type=TaskCategory.SEARCH.value,
                    success=True,
                )
                return results
            except Exception as exc:
                errors.append(f"{name}: {exc}")
                self.store.record_api_usage(
                    provider=name,
                    model="web_search",
                    task_type=TaskCategory.SEARCH.value,
                    success=False,
                    error_msg=str(exc),
                )
        raise ProviderError("Web search failed: " + " | ".join(errors))

    async def translate(self, text: str, target_language: str = "English") -> AIResponse:
        prompt = (
            f"Translate the following text accurately into {target_language}. "
            "Preserve tone and meaning. Return only the translation.\n\n"
            f"{text}"
        )
        return await self.complete(
            messages=[ChatMessage(role="user", content=prompt)],
            system_prompt="You are a precise translator supporting Hindi, Hinglish, and English.",
            task=TaskCategory.TRANSLATION,
            temperature=0.2,
            max_tokens=512,
        )
