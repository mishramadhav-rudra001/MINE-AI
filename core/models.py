"""Shared data models across MEERANVI AI modules."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AssistantState(str, Enum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    STOPPED = "stopped"
    ERROR = "error"


class TaskCategory(str, Enum):
    CHAT = "chat"
    REASONING = "reasoning"
    VISION = "vision"
    TRANSLATION = "translation"
    STT = "stt"
    TTS = "tts"
    SEARCH = "search"


class ChatMessage(BaseModel):
    role: str  # system | user | assistant | tool
    content: str
    timestamp: str = Field(default_factory=utc_now_iso)
    provider: str = ""
    model: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class AIResponse(BaseModel):
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: float = 0.0
    cached: bool = False
    raw: dict[str, Any] = Field(default_factory=dict)


class ProviderUsageStats(BaseModel):
    provider: str
    requests: int = 0
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    last_used: str = ""
    last_error: str = ""


class HardwareSnapshot(BaseModel):
    timestamp: str = Field(default_factory=utc_now_iso)
    os_name: str = ""
    os_version: str = ""
    hostname: str = ""
    uptime_seconds: float = 0.0

    cpu_name: str = ""
    cpu_cores_physical: int = 0
    cpu_cores_logical: int = 0
    cpu_percent: float = 0.0
    cpu_per_core: list[float] = Field(default_factory=list)
    cpu_freq_mhz: float = 0.0

    ram_total_gb: float = 0.0
    ram_used_gb: float = 0.0
    ram_available_gb: float = 0.0
    ram_percent: float = 0.0

    gpu_name: str = "Unknown"
    gpu_driver: str = ""
    gpu_vram_gb: float = 0.0
    gpu_note: str = ""

    disks: list[dict[str, Any]] = Field(default_factory=list)
    network_sent_mb: float = 0.0
    network_recv_mb: float = 0.0
    network_up_kbps: float = 0.0
    network_down_kbps: float = 0.0

    battery_percent: float | None = None
    battery_plugged: bool | None = None
    battery_note: str = "Desktop AC Power (No Battery)"

    temperatures: dict[str, float] = Field(default_factory=dict)
    temperature_note: str = ""


class SecurityDecision(BaseModel):
    allowed: bool
    requires_confirmation: bool = False
    reason: str = ""
    risk_level: str = "low"  # low | medium | high | blocked
    confirmation_prompt: str = ""


class AutomationResult(BaseModel):
    success: bool
    action: str
    message: str
    data: dict[str, Any] = Field(default_factory=dict)


class VisionAnalysis(BaseModel):
    screenshot_path: str
    active_window: str = ""
    visible_windows: list[str] = Field(default_factory=list)
    analysis_text: str = ""
    provider: str = ""
    sent_to_cloud: bool = False
