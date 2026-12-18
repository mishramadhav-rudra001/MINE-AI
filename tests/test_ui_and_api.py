"""Integration tests for PySide6 MainWindow instantiation and Local FastAPI server."""

import os
from pathlib import Path

from fastapi.testclient import TestClient
from PySide6.QtWidgets import QApplication

from config.settings import MeeranviSettings
from core.api_server import LocalAPIServer
from core.async_runner import AsyncBridge
from core.brain import MeeranviBrain
from database.sqlite_store import SQLiteStore
from desktop.main_window import MeeranviMainWindow
from security.policy import SecurityManager
from services.ai.router import AIRouter
from services.automation.executor import AutomationExecutor
from services.hardware.monitor import HardwareMonitorService
from services.memory.memory_service import MemoryService
from services.stt.service import STTService
from services.tts.service import TTSService
from services.vision.screen_vision import ScreenVisionService
from services.voice.audio_engine import VoiceEngine


def test_desktop_window_and_local_api(tmp_path: Path) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])

    store = SQLiteStore(tmp_path / "ui.db")
    settings = MeeranviSettings()
    settings.security.allowed_directories = [str(tmp_path)]
    sec = SecurityManager(settings, store)
    router = AIRouter(settings, store)
    executor = AutomationExecutor(sec, store)
    hw = HardwareMonitorService()
    vision = ScreenVisionService(settings, sec, router)
    mem = MemoryService(store)
    stt = STTService(settings, store)
    tts = TTSService(settings, store)
    voice = VoiceEngine(settings, stt)

    brain = MeeranviBrain(settings, store, sec, router, executor, hw, vision, mem)
    bridge = AsyncBridge()
    bridge.start()
    api = LocalAPIServer(brain, bridge)

    # Test FastAPI endpoints
    client = TestClient(api.app)
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["user"] == "Madhav"

    r_hw = client.get("/hardware")
    assert r_hw.status_code == 200
    assert r_hw.json()["ram_total_gb"] > 0

    r_chat = client.post("/chat", json={"message": "Hey Meeranvi"})
    assert r_chat.status_code == 200
    assert "Madhav" in r_chat.json()["reply"]

    # Test PySide6 MainWindow instantiation & clean close
    win = MeeranviMainWindow(
        settings=settings,
        bridge=bridge,
        brain=brain,
        stt=stt,
        tts=tts,
        voice=voice,
        api_server=api,
    )
    assert "MEERANVI" in win.windowTitle()
    win.close()
    app.processEvents()
