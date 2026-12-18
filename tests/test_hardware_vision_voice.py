"""Tests for HardwareMonitorService, ScreenVisionService, and Voice WAV helpers."""

from pathlib import Path

import pytest

from config.settings import MeeranviSettings
from database.sqlite_store import SQLiteStore
from providers.whisper.adapter import pcm16_to_wav_bytes
from security.policy import SecurityManager
from services.ai.router import AIRouter
from services.automation.executor import ConfirmationRequiredError
from services.hardware.monitor import HardwareMonitorService
from services.vision.screen_vision import ScreenVisionService


@pytest.mark.asyncio
async def test_hardware_snapshot_real() -> None:
    hw = HardwareMonitorService()
    snap = await hw.snapshot()
    assert snap.cpu_cores_logical >= 1
    assert snap.ram_total_gb > 0
    assert len(snap.disks) >= 1
    summary = hw.format_summary(snap)
    assert "CPU:" in summary and "RAM:" in summary


@pytest.mark.asyncio
async def test_vision_permission_gate(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "vis.db")
    settings = MeeranviSettings()
    settings.security.require_screenshot_permission = True
    sec = SecurityManager(settings, store)
    router = AIRouter(settings, store)
    vision = ScreenVisionService(settings, sec, router)

    active, windows = vision.get_window_context()
    assert isinstance(windows, list)

    with pytest.raises(ConfirmationRequiredError):
        await vision.capture_and_analyze("Check screen", confirmed=False)

    store.close()


def test_pcm16_wav_encoding() -> None:
    pcm = b"\x00\x00" * 1600
    wav = pcm16_to_wav_bytes(pcm, sample_rate=16000)
    assert wav[:4] == b"RIFF"
    assert b"WAVE" in wav[:16]
