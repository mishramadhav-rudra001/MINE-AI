"""Speech-to-Text service with provider switching and fallback."""

from __future__ import annotations

import logging

from config.settings import MeeranviSettings
from core.models import TaskCategory
from database.sqlite_store import SQLiteStore
from providers.base import ProviderError
from providers.whisper.adapter import build_stt_providers

logger = logging.getLogger("meeranvi.stt")


class STTService:
    """Routes PCM audio transcription to the active STT provider with fallback."""

    def __init__(self, settings: MeeranviSettings, store: SQLiteStore) -> None:
        self.settings = settings
        self.store = store
        self.providers = build_stt_providers(settings.voice)

    def reload(self) -> None:
        self.providers = build_stt_providers(self.settings.voice)

    async def transcribe(self, audio_pcm16: bytes, sample_rate: int = 16000) -> str:
        if not audio_pcm16:
            return ""
        preferred = self.settings.voice.stt_provider
        order = [preferred, "google_web", "groq_whisper", "gemini_stt", "openai_whisper"]
        seen: set[str] = set()
        errors: list[str] = []

        for name in order:
            if name in seen:
                continue
            seen.add(name)
            prov = self.providers.get(name)
            if not prov or not prov.is_configured():
                continue
            try:
                text = await prov.transcribe(
                    audio_pcm16=audio_pcm16,
                    sample_rate=sample_rate,
                    language=self.settings.voice.stt_language,
                )
                self.store.record_api_usage(
                    provider=name,
                    model=name,
                    task_type=TaskCategory.STT.value,
                    success=True,
                )
                return text.strip()
            except Exception as exc:
                logger.warning("STT provider '%s' failed: %s", name, exc)
                errors.append(f"{name}: {exc}")
                self.store.record_api_usage(
                    provider=name,
                    model=name,
                    task_type=TaskCategory.STT.value,
                    success=False,
                    error_msg=str(exc),
                )

        raise ProviderError("All STT providers failed: " + " | ".join(errors))
