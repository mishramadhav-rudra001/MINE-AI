"""Settings, secure credential storage, and runtime configuration for MEERANVI AI."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

import keyring
from dotenv import load_dotenv
from pydantic import BaseModel, Field

logger = logging.getLogger("meeranvi.config")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
DATA_DIR = PROJECT_ROOT / "database"
SCREENSHOT_DIR = PROJECT_ROOT / "logs" / "screenshots"
USER_SETTINGS_PATH = CONFIG_DIR / "user_settings.json"
KEYRING_SERVICE = "MeeranviAI"

# Load .env if present (never overrides explicit environment variables)
load_dotenv(PROJECT_ROOT / ".env", override=False)


class ProviderEndpointConfig(BaseModel):
    """Configuration for a single AI/Voice/Search provider."""

    enabled: bool = True
    model: str = ""
    base_url: str = ""
    timeout_seconds: float = 30.0
    max_retries: int = 2
    rate_limit_rpm: int = 30
    cost_per_1k_input_tokens: float = 0.0
    cost_per_1k_output_tokens: float = 0.0
    is_free_tier: bool = True


class SecurityConfig(BaseModel):
    """Security and permission policy settings."""

    require_confirm_delete: bool = True
    require_confirm_power: bool = True
    require_confirm_install: bool = True
    require_confirm_admin: bool = True
    require_screenshot_permission: bool = True
    allow_screen_cloud_upload: bool = False
    allow_unlisted_apps: bool = False
    allowed_apps: list[str] = Field(
        default_factory=lambda: [
            "notepad",
            "calc",
            "mspaint",
            "explorer",
            "chrome",
            "msedge",
            "firefox",
            "code",
            "cmd",
            "powershell",
            "wt",
            "vlc",
            "spotify",
            "taskmgr",
            "snippingtool",
        ]
    )
    allowed_directories: list[str] = Field(
        default_factory=lambda: [
            str(PROJECT_ROOT),
            str(Path.home() / "Desktop"),
            str(Path.home() / "Documents"),
            str(Path.home() / "Downloads"),
        ]
    )


class VoiceConfig(BaseModel):
    """Voice assistant configuration."""

    stt_provider: str = "google_web"
    stt_language: str = "en-IN"
    tts_provider: str = "edge_tts"
    edge_voice: str = "en-IN-NeerjaNeural"
    edge_rate: str = "+0%"
    edge_pitch: str = "+0Hz"
    pyttsx3_rate: int = 175
    pyttsx3_volume: float = 0.95
    wake_phrase: str = "hey meeranvi"
    listen_mode: str = "push_to_talk"  # push_to_talk | wake_word | continuous
    mic_device_index: int | None = None
    sample_rate: int = 16000
    silence_threshold: float = 0.015
    silence_duration_sec: float = 1.3


class MeeranviSettings(BaseModel):
    """Root persistent settings model."""

    user_name: str = "Madhav"
    assistant_name: str = "MEERANVI"
    default_ai_provider: str = "gemini"
    fallback_ai_providers: list[str] = Field(
        default_factory=lambda: ["groq", "openrouter", "openai", "ollama"]
    )
    default_vision_provider: str = "gemini"
    default_search_provider: str = "duckduckgo"
    default_translation_provider: str = "ai_router"

    ai_providers: dict[str, ProviderEndpointConfig] = Field(
        default_factory=lambda: {
            "gemini": ProviderEndpointConfig(
                enabled=True,
                model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                base_url="https://generativelanguage.googleapis.com/v1beta",
                rate_limit_rpm=15,
                is_free_tier=True,
            ),
            "groq": ProviderEndpointConfig(
                enabled=True,
                model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                base_url="https://api.groq.com/openai/v1",
                rate_limit_rpm=30,
                is_free_tier=True,
            ),
            "openrouter": ProviderEndpointConfig(
                enabled=True,
                model=os.getenv(
                    "OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free"
                ),
                base_url="https://openrouter.ai/api/v1",
                rate_limit_rpm=20,
                is_free_tier=True,
            ),
            "openai": ProviderEndpointConfig(
                enabled=True,
                model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
                rate_limit_rpm=60,
                cost_per_1k_input_tokens=0.00015,
                cost_per_1k_output_tokens=0.00060,
                is_free_tier=False,
            ),
            "ollama": ProviderEndpointConfig(
                enabled=False,
                model=os.getenv("OLLAMA_MODEL", "llama3.2:3b"),
                base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
                timeout_seconds=45.0,
                rate_limit_rpm=120,
                is_free_tier=True,
            ),
        }
    )

    voice: VoiceConfig = Field(default_factory=VoiceConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    fastapi_host: str = os.getenv("MEERANVI_API_HOST", "127.0.0.1")
    fastapi_port: int = int(os.getenv("MEERANVI_API_PORT", "8765"))


# Mapping of provider/service name -> environment variable name
API_KEY_ENV_MAP: dict[str, str] = {
    "gemini": "GEMINI_API_KEY",
    "openai": "OPENAI_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "tavily": "TAVILY_API_KEY",
}


class CredentialStore:
    """Secure API key resolver: checks OS keyring first, then environment/.env."""

    @staticmethod
    def get_key(provider: str) -> str:
        env_var = API_KEY_ENV_MAP.get(provider.lower(), f"{provider.upper()}_API_KEY")
        try:
            secret = keyring.get_password(KEYRING_SERVICE, provider.lower())
            if secret:
                return secret.strip()
        except Exception as exc:
            logger.debug("Keyring lookup failed for %s: %s", provider, exc)
        return os.getenv(env_var, "").strip()

    @staticmethod
    def set_key(provider: str, value: str) -> bool:
        value = value.strip()
        env_var = API_KEY_ENV_MAP.get(provider.lower(), f"{provider.upper()}_API_KEY")
        try:
            if value:
                keyring.set_password(KEYRING_SERVICE, provider.lower(), value)
                os.environ[env_var] = value
            else:
                try:
                    keyring.delete_password(KEYRING_SERVICE, provider.lower())
                except Exception:
                    pass
                os.environ.pop(env_var, None)
            return True
        except Exception as exc:
            logger.warning("Could not store key in keyring for %s: %s", provider, exc)
            if value:
                os.environ[env_var] = value
            return False

    @staticmethod
    def has_key(provider: str) -> bool:
        return bool(CredentialStore.get_key(provider))

    @staticmethod
    def masked_key(provider: str) -> str:
        val = CredentialStore.get_key(provider)
        if not val:
            return "Not configured"
        if len(val) <= 8:
            return "****"
        return f"{val[:4]}...{val[-4:]}"


def load_settings() -> MeeranviSettings:
    """Load persisted settings from JSON or create defaults."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if USER_SETTINGS_PATH.exists():
        try:
            raw: dict[str, Any] = json.loads(
                USER_SETTINGS_PATH.read_text(encoding="utf-8")
            )
            return MeeranviSettings.model_validate(raw)
        except Exception as exc:
            logger.warning("Failed to parse user_settings.json, using defaults: %s", exc)
    settings = MeeranviSettings()
    save_settings(settings)
    return settings


def save_settings(settings: MeeranviSettings) -> None:
    """Persist non-secret settings to config/user_settings.json."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    USER_SETTINGS_PATH.write_text(
        settings.model_dump_json(indent=2), encoding="utf-8"
    )
