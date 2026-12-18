"""Independent TTS adapters: Edge TTS (free neural voices) and pyttsx3 (offline SAPI5)."""

from __future__ import annotations

import asyncio
import io
import logging
import threading
from typing import Any, Callable

import edge_tts
import numpy as np
import pyttsx3
import sounddevice as sd
import soundfile as sf

from config.settings import VoiceConfig
from providers.base import BaseTTSProvider, ProviderError

logger = logging.getLogger("meeranvi.tts")

DEFAULT_EDGE_VOICES: list[dict[str, str]] = [
    {"id": "en-IN-NeerjaNeural", "label": "Neerja (English India - Female)"},
    {"id": "en-IN-PrabhatNeural", "label": "Prabhat (English India - Male)"},
    {"id": "hi-IN-SwaraNeural", "label": "Swara (Hindi India - Female)"},
    {"id": "hi-IN-MadhurNeural", "label": "Madhur (Hindi India - Male)"},
    {"id": "en-US-AriaNeural", "label": "Aria (English US - Female)"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia (English UK - Female)"},
]


class EdgeTTSProvider(BaseTTSProvider):
    """Free neural TTS using Microsoft Edge online voices + interruptible sounddevice playback."""

    name = "edge_tts"

    def __init__(self, voice_cfg: VoiceConfig) -> None:
        self.voice_cfg = voice_cfg

    def is_configured(self) -> bool:
        return True

    async def synthesize_audio(self, text: str) -> tuple[np.ndarray, int]:
        communicate = edge_tts.Communicate(
            text=text,
            voice=self.voice_cfg.edge_voice,
            rate=self.voice_cfg.edge_rate,
            pitch=self.voice_cfg.edge_pitch,
        )
        mp3_chunks: list[bytes] = []
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                mp3_chunks.append(chunk["data"])
        if not mp3_chunks:
            raise ProviderError("Edge TTS produced empty audio.")

        raw_bytes = b"".join(mp3_chunks)
        data, samplerate = sf.read(io.BytesIO(raw_bytes), dtype="float32")
        if data.ndim == 1:
            data = data[:, np.newaxis]
        return data, int(samplerate)

    async def speak(
        self,
        text: str,
        on_level: Callable[[float], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> None:
        data, samplerate = await self.synthesize_audio(text)

        def _play_blocking() -> None:
            block_size = max(512, samplerate // 25)  # ~40ms chunks for responsive interrupt & orb
            channels = data.shape[1]
            with sd.OutputStream(
                samplerate=samplerate,
                channels=channels,
                dtype="float32",
            ) as stream:
                for start in range(0, len(data), block_size):
                    if stop_event and stop_event.is_set():
                        break
                    chunk = data[start : start + block_size]
                    stream.write(chunk)
                    if on_level:
                        rms = float(np.sqrt(np.mean(chunk**2)))
                        on_level(min(1.0, rms * 4.5))
            if on_level:
                on_level(0.0)

        await asyncio.to_thread(_play_blocking)

    async def list_voices(self) -> list[dict[str, str]]:
        try:
            voices = await edge_tts.list_voices()
            filtered = [
                {
                    "id": v["ShortName"],
                    "label": f"{v.get('FriendlyName', v['ShortName'])} ({v.get('Locale', '')})",
                }
                for v in voices
                if v.get("Locale", "").startswith(("en-IN", "hi-IN", "en-US", "en-GB"))
            ]
            return filtered or DEFAULT_EDGE_VOICES
        except Exception:
            return DEFAULT_EDGE_VOICES


class Pyttsx3TTSProvider(BaseTTSProvider):
    """Offline Windows SAPI5 TTS fallback (no internet required)."""

    name = "pyttsx3"

    def __init__(self, voice_cfg: VoiceConfig) -> None:
        self.voice_cfg = voice_cfg
        self._lock = threading.Lock()

    def is_configured(self) -> bool:
        return True

    async def speak(
        self,
        text: str,
        on_level: Callable[[float], None] | None = None,
        stop_event: threading.Event | None = None,
    ) -> None:
        def _run() -> None:
            with self._lock:
                engine = pyttsx3.init()
                try:
                    engine.setProperty("rate", self.voice_cfg.pyttsx3_rate)
                    engine.setProperty("volume", self.voice_cfg.pyttsx3_volume)
                    if on_level:
                        on_level(0.45)
                    if not (stop_event and stop_event.is_set()):
                        engine.say(text)
                        engine.runAndWait()
                finally:
                    try:
                        engine.stop()
                    except Exception:
                        pass
                    if on_level:
                        on_level(0.0)

        await asyncio.to_thread(_run)

    async def list_voices(self) -> list[dict[str, str]]:
        def _get() -> list[dict[str, str]]:
            try:
                engine = pyttsx3.init()
                voices = engine.getProperty("voices") or []
                return [{"id": v.id, "label": v.name} for v in voices]
            except Exception:
                return [{"id": "default", "label": "Windows SAPI Default"}]

        return await asyncio.to_thread(_get)
