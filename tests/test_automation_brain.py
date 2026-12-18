"""Tests for FileManager, AutomationExecutor, and MeeranviBrain local intents."""

from pathlib import Path

import pytest

from config.settings import MeeranviSettings
from core.brain import MeeranviBrain
from database.sqlite_store import SQLiteStore
from security.policy import SecurityManager
from services.ai.router import AIRouter
from services.automation.executor import AutomationExecutor, ConfirmationRequiredError
from services.hardware.monitor import HardwareMonitorService
from services.memory.memory_service import MemoryService
from services.vision.screen_vision import ScreenVisionService


@pytest.mark.asyncio
async def test_file_automation_and_brain_intents(tmp_path: Path) -> None:
    store = SQLiteStore(tmp_path / "brain.db")
    settings = MeeranviSettings()
    settings.security.allowed_directories = [str(tmp_path)]
    sec = SecurityManager(settings, store)
    router = AIRouter(settings, store)
    executor = AutomationExecutor(sec, store)
    hw = HardwareMonitorService()
    vision = ScreenVisionService(settings, sec, router)
    mem = MemoryService(store)

    brain = MeeranviBrain(
        settings=settings,
        store=store,
        security=sec,
        ai_router=router,
        automation=executor,
        hardware=hw,
        vision=vision,
        memory=mem,
    )

    # Greeting local intent
    turn1 = await brain.handle_user_input("Hey Meeranvi")
    assert "Madhav" in turn1.reply
    assert turn1.provider == "local"

    # Hardware status local intent
    turn2 = await brain.handle_user_input("check hardware status")
    assert "CPU:" in turn2.reply

    # Preference memory local intent
    turn3 = await brain.handle_user_input("remember favorite_language is Python")
    assert mem.get_preference("favorite_language") == "Python"

    # File operations within permitted temp folder
    folder = tmp_path / "messy"
    res_dir = await executor.execute("create_folder", {"path": str(folder)})
    assert res_dir.success

    res_file = await executor.execute(
        "create_file", {"path": str(folder / "notes.txt"), "content": "hello"}
    )
    assert res_file.success

    res_org = await executor.execute("organize_folder", {"path": str(folder)})
    assert res_org.success
    assert (folder / "Documents" / "notes.txt").exists()

    # Deletion requires confirmation first
    with pytest.raises(ConfirmationRequiredError):
        await executor.execute("delete_file", {"path": str(folder / "Documents" / "notes.txt")})

    res_del = await executor.execute(
        "delete_file",
        {"path": str(folder / "Documents" / "notes.txt")},
        confirmed=True,
    )
    assert res_del.success
    assert not (folder / "Documents" / "notes.txt").exists()

    store.close()
