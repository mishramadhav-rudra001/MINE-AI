"""Entry point for MEERANVI AI Personal Desktop Assistant."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from config.settings import load_settings
from core.api_server import LocalAPIServer
from core.async_runner import AsyncBridge
from core.brain import MeeranviBrain
from core.logging_config import setup_logging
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


def main() -> int:
    logger = setup_logging()
    logger.info("Starting MEERANVI AI...")

    settings = load_settings()
    store = SQLiteStore(Path(__file__).resolve().parent / "database" / "meeranvi.db")
    security = SecurityManager(settings, store)
    ai_router = AIRouter(settings, store)
    automation = AutomationExecutor(security, store)
    hardware = HardwareMonitorService()
    vision = ScreenVisionService(settings, security, ai_router)
    memory = MemoryService(store)

    stt = STTService(settings, store)
    tts = TTSService(settings, store)
    voice = VoiceEngine(settings, stt)

    brain = MeeranviBrain(
        settings=settings,
        store=store,
        security=security,
        ai_router=ai_router,
        automation=automation,
        hardware=hardware,
        vision=vision,
        memory=memory,
    )

    bridge = AsyncBridge()
    bridge.start()
    api_server = LocalAPIServer(
        brain=brain,
        bridge=bridge,
        host=settings.fastapi_host,
        port=settings.fastapi_port,
    )

    app = QApplication(sys.argv)
    app.setApplicationName("MEERANVI AI")
    window = MeeranviMainWindow(
        settings=settings,
        bridge=bridge,
        brain=brain,
        stt=stt,
        tts=tts,
        voice=voice,
        api_server=api_server,
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
