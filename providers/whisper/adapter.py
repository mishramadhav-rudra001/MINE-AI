"""Independent STT adapters: Google Web Speech (free), Groq Whisper, OpenAI Whisper, Gemini Audio."""

from __future__ import annotations

import asyncio
import base64
import io
import wave

import httpx
import speech_recognition as sr

from config.settings import CredentialStore, VoiceConfig
from providers.base import BaseSTTProvider, ProviderAuthError, ProviderError


def pcm16_to_wav_bytes(audio_pcm16: bytes, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(audio_pcm16)
    return buf.getvalue()


class GoogleWebSTTProvider(BaseSTTProvider):
    """Free Speech-to-Text using SpeechRecognition's Google Web Speech endpoint."""

    name = "google_web"

    def is_configured(self) -> bool:
        return True

    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = 16000,
        language: str = "en-IN",
    ) -> str:
        def _run() -> str:
            recognizer = sr.Recognizer()
            audio_data = sr.AudioData(audio_pcm16, sample_rate, 2)
            try:
                return recognizer.recognize_google(audio_data, language=language)
            except sr.UnknownValueError:
                return ""
            except sr.RequestError as exc:
                raise ProviderError(f"Google Web Speech error: {exc}") from exc

        return await asyncio.to_thread(_run)


class WhisperRESTSTTProvider(BaseSTTProvider):
    """OpenAI/Groq Whisper REST transcription adapter."""

    def __init__(self, name: str, base_url: str, model: str, key_name: str) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.key_name = key_name

    def is_configured(self) -> bool:
        return CredentialStore.has_key(self.key_name)

    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = 16000,
        language: str = "en-IN",
    ) -> str:
        api_key = CredentialStore.get_key(self.key_name)
        if not api_key:
            raise ProviderAuthError(f"{self.name} API key is not configured.")

        wav_bytes = pcm16_to_wav_bytes(audio_pcm16, sample_rate)
        lang_short = language.split("-")[0] if language else "en"
        files = {"file": ("audio.wav", wav_bytes, "audio/wav")}
        data = {"model": self.model, "language": lang_short}
        headers = {"Authorization": f"Bearer {api_key}"}

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.base_url}/audio/transcriptions",
                headers=headers,
                data=data,
                files=files,
            )
        if resp.status_code in (401, 403):
            raise ProviderAuthError(f"{self.name} auth failed ({resp.status_code}).")
        if resp.status_code >= 400:
            raise ProviderError(f"{self.name} STT error ({resp.status_code}): {resp.text[:200]}")
        return (resp.json().get("text") or "").strip()


class GeminiAudioSTTProvider(BaseSTTProvider):
    """Multimodal Gemini audio transcription supporting Hindi, Hinglish, and English."""

    name = "gemini_stt"

    def __init__(self, model: str = "gemini-2.5-flash") -> None:
        self.model = model

    def is_configured(self) -> bool:
        return CredentialStore.has_key("gemini")

    async def transcribe(
        self,
        audio_pcm16: bytes,
        sample_rate: int = 16000,
        language: str = "en-IN",
    ) -> str:
        api_key = CredentialStore.get_key("gemini")
        if not api_key:
            raise ProviderAuthError("Gemini API key is not configured.")

        wav_bytes = pcm16_to_wav_bytes(audio_pcm16, sample_rate)
        b64 = base64.b64encode(wav_bytes).decode("ascii")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                f"Transcribe the spoken audio verbatim (hint language: {language}, "
                                "may include English, Hindi, or Hinglish). Return only the transcript text, "
                                "or an empty string if there is only silence/noise."
                            )
                        },
                        {"inline_data": {"mime_type": "audio/wav", "data": b64}},
                    ],
                }
            ],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 256},
        }
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(url, params={"key": api_key}, json=payload)
        if resp.status_code >= 400:
            raise ProviderError(f"Gemini STT error ({resp.status_code}): {resp.text[:200]}")
        candidates = resp.json().get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts).strip()


def build_stt_providers(voice_cfg: VoiceConfig) -> dict[str, BaseSTTProvider]:
    return {
        "google_web": GoogleWebSTTProvider(),
        "groq_whisper": WhisperRESTSTTProvider(
            name="groq_whisper",
            base_url="https://api.groq.com/openai/v1",
            model="whisper-large-v3-turbo",
            key_name="groq",
        ),
        "openai_whisper": WhisperRESTSTTProvider(
            name="openai_whisper",
            base_url="https://api.openai.com/v1",
            model="whisper-1",
            key_name="openai",
        ),
        "gemini_stt": GeminiAudioSTTProvider(),
    }
