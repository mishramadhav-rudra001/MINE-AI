"""Microphone audio engine supporting Push-to-Talk, Wake Word, and Continuous modes."""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Callable

import numpy as np
import sounddevice as sd

from config.settings import MeeranviSettings
from services.stt.service import STTService

logger = logging.getLogger("meeranvi.voice")


def list_input_devices() -> list[dict[str, object]]:
    """Return available audio input devices."""
    devices = []
    try:
        for idx, dev in enumerate(sd.query_devices()):
            if int(dev.get("max_input_channels", 0)) > 0:
                devices.append({"index": idx, "name": str(dev.get("name", f"Mic {idx}"))})
    except Exception as exc:
        logger.warning("Failed enumerating microphones: %s", exc)
    return devices


class VoiceEngine:
    """Handles low-overhead microphone capture, VAD utterance detection, and wake-word loops."""

    def __init__(self, settings: MeeranviSettings, stt: STTService) -> None:
        self.settings = settings
        self.stt = stt
        self._ptt_active = False
        self._ptt_chunks: list[bytes] = []
        self._ptt_stream: sd.InputStream | None = None
        self._ptt_lock = threading.Lock()

        self._bg_running = False
        self._bg_task: asyncio.Task[None] | None = None

    def start_push_to_talk(self, on_level: Callable[[float], None] | None = None) -> None:
        with self._ptt_lock:
            if self._ptt_active:
                return
            self._ptt_chunks = []
            self._ptt_active = True
            sr_rate = self.settings.voice.sample_rate
            dev = self.settings.voice.mic_device_index

            def _cb(indata: np.ndarray, frames: int, time_info: object, status: object) -> None:
                if not self._ptt_active:
                    return
                pcm = np.clip(indata[:, 0], -1.0, 1.0)
                pcm16 = (pcm * 32767.0).astype(np.int16).tobytes()
                self._ptt_chunks.append(pcm16)
                if on_level:
                    rms = float(np.sqrt(np.mean(pcm**2)))
                    on_level(min(1.0, rms * 8.0))

            self._ptt_stream = sd.InputStream(
                samplerate=sr_rate,
                channels=1,
                dtype="float32",
                device=dev,
                callback=_cb,
                blocksize=1024,
            )
            self._ptt_stream.start()
            logger.info("Push-to-talk recording started")

    def stop_push_to_talk(self) -> bytes:
        with self._ptt_lock:
            self._ptt_active = False
            if self._ptt_stream is not None:
                try:
                    self._ptt_stream.stop()
                    self._ptt_stream.close()
                except Exception as exc:
                    logger.debug("Error closing PTT stream: %s", exc)
                self._ptt_stream = None
            pcm = b"".join(self._ptt_chunks)
            self._ptt_chunks = []
            logger.info("Push-to-talk stopped (%d bytes)", len(pcm))
            return pcm

    async def capture_vad_utterance(
        self,
        max_seconds: float = 10.0,
        on_level: Callable[[float], None] | None = None,
        stop_flag: Callable[[], bool] | None = None,
    ) -> bytes:
        """Capture a single spoken utterance using lightweight RMS energy VAD."""
        sr_rate = self.settings.voice.sample_rate
        threshold = self.settings.voice.silence_threshold
        silence_limit = self.settings.voice.silence_duration_sec
        dev = self.settings.voice.mic_device_index

        def _record() -> bytes:
            block = 1024
            chunks: list[bytes] = []
            heard_speech = False
            last_speech_time = time.monotonic()
            started = time.monotonic()

            with sd.InputStream(
                samplerate=sr_rate,
                channels=1,
                dtype="float32",
                device=dev,
                blocksize=block,
            ) as stream:
                while time.monotonic() - started < max_seconds:
                    if stop_flag and stop_flag():
                        break
                    data, _ = stream.read(block)
                    mono = np.clip(data[:, 0], -1.0, 1.0)
                    rms = float(np.sqrt(np.mean(mono**2)))
                    if on_level:
                        on_level(min(1.0, rms * 8.0))
                    if rms >= threshold:
                        heard_speech = True
                        last_speech_time = time.monotonic()
                    if heard_speech:
                        chunks.append((mono * 32767.0).astype(np.int16).tobytes())
                        if time.monotonic() - last_speech_time >= silence_limit:
                            break
                    elif time.monotonic() - started > 4.0:
                        # No speech detected within 4s
                        break
            if on_level:
                on_level(0.0)
            return b"".join(chunks)

        return await asyncio.to_thread(_record)

    def start_background_listener(
        self,
        loop: asyncio.AbstractEventLoop,
        on_transcript: Callable[[str], None],
        on_level: Callable[[float], None] | None = None,
        is_tts_speaking: Callable[[], bool] | None = None,
    ) -> None:
        self.stop_background_listener()
        self._bg_running = True

        async def _worker() -> None:
            logger.info("Background voice listener started (%s)", self.settings.voice.listen_mode)
            while self._bg_running:
                mode = self.settings.voice.listen_mode
                if mode == "push_to_talk":
                    await asyncio.sleep(0.3)
                    continue
                if is_tts_speaking and is_tts_speaking():
                    await asyncio.sleep(0.2)
                    continue

                try:
                    pcm = await self.capture_vad_utterance(
                        max_seconds=9.0,
                        on_level=on_level,
                        stop_flag=lambda: not self._bg_running
                        or self.settings.voice.listen_mode == "push_to_talk",
                    )
                    if not pcm or len(pcm) < 3200:
                        await asyncio.sleep(0.15)
                        continue
                    text = await self.stt.transcribe(pcm, self.settings.voice.sample_rate)
                    if not text:
                        continue

                    if mode == "wake_word":
                        wake = self.settings.voice.wake_phrase.strip().lower()
                        lowered = text.lower()
                        if wake in lowered:
                            # Strip wake phrase and pass remaining command, or prompt if only wake word spoken
                            after = lowered.split(wake, 1)[1].strip(" ,.!?")
                            on_transcript(after if after else "Hey Meeranvi")
                    elif mode == "continuous":
                        on_transcript(text)
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.debug("Background listener cycle error: %s", exc)
                    await asyncio.sleep(0.6)

        self._bg_task = asyncio.run_coroutine_threadsafe(_worker(), loop)  # type: ignore[assignment]

    def stop_background_listener(self) -> None:
        self._bg_running = False
        if self._bg_task is not None:
            try:
                self._bg_task.cancel()
            except Exception:
                pass
            self._bg_task = None
