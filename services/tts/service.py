"""Interruptible Text-to-Speech service with Edge TTS and offline SAPI5 fallback."""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Callable

from config.settings import MeeranviSettings
from core.models import TaskCategory
from database.sqlite_store import SQLiteStore
from providers.edge_tts.adapter import EdgeTTSProvider, Pyttsx3TTSProvider

logger = logging.getLogger("meeranvi.tts")


class TTSService:
    """Manages spoken responses, voice selection, and instant speech interruption."""

    def __init__(self, settings: MeeranviSettings, store: SQLiteStore) -> None:
        self.settings = settings
        self.store = store
        self.edge = EdgeTTSProvider(settings.voice)
        self.offline = Pyttsx3TTSProvider(settings.voice)
        self._stop_event = threading.Event()
        self._speak_lock = asyncio.Lock()
        self._is_speaking = False

    @property
    def is_speaking(self) -> bool:
        return self._is_speaking

    def interrupt(self) -> None:
        """Immediately stop ongoing speech playback."""
        self._stop_event.set()
        self._is_speaking = False

    async def list_voices(self) -> list[dict[str, str]]:
        if self.settings.voice.tts_provider == "pyttsx3":
            return await self.offline.list_voices()
        return await self.edge.list_voices()

    async def speak(
        self,
        text: str,
        on_level: Callable[[float], None] | None = None,
        on_state: Callable[[bool], None] | None = None,
    ) -> None:
        clean = text.strip()
        if not clean:
            return

        # Interrupt any previous speech before taking the lock
        self.interrupt()
        async with self._speak_lock:
            self._stop_event.clear()
            self._is_speaking = True
            if on_state:
                on_state(True)

            providers = (
                [self.offline, self.edge]
                if self.settings.voice.tts_provider == "pyttsx3"
                else [self.edge, self.offline]
            )
            try:
                for prov in providers:
                    if self._stop_event.is_set():
                        break
                    try:
                        await prov.speak(
                            clean,
                            on_level=on_level,
                            stop_event=self._stop_event,
                        )
                        self.store.record_api_usage(
                            provider=prov.name,
                            model=self.settings.voice.edge_voice
                            if prov.name == "edge_tts"
                            else "sapi5",
                            task_type=TaskCategory.TTS.value,
                            success=True,
                        )
                        break
                    except Exception as exc:
                        logger.warning("TTS provider '%s' failed: %s", prov.name, exc)
                        self.store.record_api_usage(
                            provider=prov.name,
                            model=prov.name,
                            task_type=TaskCategory.TTS.value,
                            success=False,
                            error_msg=str(exc),
                        )
            finally:
                self._is_speaking = False
                if on_level:
                    on_level(0.0)
                if on_state:
                    on_state(False)
