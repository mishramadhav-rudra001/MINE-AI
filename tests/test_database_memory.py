"""Tests for SQLiteStore and MemoryService."""

from pathlib import Path

from core.models import ChatMessage
from database.sqlite_store import SQLiteStore
from services.memory.memory_service import MemoryService


def test_memory_crud_and_usage(tmp_path: Path) -> None:
    db_file = tmp_path / "test_meeranvi.db"
    store = SQLiteStore(db_file)
    memory = MemoryService(store)

    # Messages
    msg_id = memory.add_message(ChatMessage(role="user", content="Hello Meeranvi"))
    assert msg_id > 0
    memory.add_message(
        ChatMessage(role="assistant", content="Hello Madhav!", provider="local", model="intent")
    )
    rows = memory.get_history_rows(limit=10)
    assert len(rows) == 2
    assert rows[0]["content"] == "Hello Meeranvi"

    # Search & delete message
    found = store.search_messages("Madhav")
    assert len(found) == 1
    memory.delete_message(msg_id)
    assert len(memory.get_history_rows(limit=10)) == 1

    # Preferences
    memory.set_preference("theme", "dark_neon")
    assert memory.get_preference("theme") == "dark_neon"
    memory.delete_preference("theme")
    assert memory.get_preference("theme", "default") == "default"

    # Frequent apps
    store.record_app_launch("notepad")
    store.record_app_launch("notepad")
    apps = memory.list_frequent_apps()
    assert apps[0]["app_name"] == "notepad"
    assert apps[0]["launch_count"] == 2
    memory.delete_frequent_app("notepad")
    assert memory.list_frequent_apps() == []

    # Custom commands
    memory.upsert_custom_command("work mode", "open_app", '{"app": "code"}', "Launch VS Code")
    cmd = memory.find_custom_command("WORK MODE")
    assert cmd is not None
    assert cmd["action_type"] == "open_app"
    memory.delete_custom_command(cmd["id"])
    assert memory.find_custom_command("work mode") is None

    # API usage
    store.record_api_usage("gemini", "gemini-2.5-flash", "chat", 100, 50, 0.0, 120.5, True)
    summary = store.get_usage_summary()
    assert len(summary) == 1
    assert summary[0].requests == 1
    assert summary[0].input_tokens == 100

    store.close()
