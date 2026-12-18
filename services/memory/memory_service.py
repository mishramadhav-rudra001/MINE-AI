"""Personal memory service: preferences, conversation history, frequent apps, custom commands."""

from __future__ import annotations

from typing import Any

from core.models import ChatMessage
from database.sqlite_store import SQLiteStore


class MemoryService:
    """High-level interface over SQLiteStore for Meeranvi's persistent memory."""

    def __init__(self, store: SQLiteStore) -> None:
        self.store = store
        self.active_conversation_id = store.get_or_create_default_conversation()

    def add_message(self, msg: ChatMessage) -> int:
        return self.store.add_message(self.active_conversation_id, msg)

    def get_recent_messages(self, limit: int = 16) -> list[ChatMessage]:
        rows = self.store.get_messages(self.active_conversation_id, limit=limit)
        return [
            ChatMessage(
                role=r["role"],
                content=r["content"],
                timestamp=r["timestamp"],
                provider=r["provider"] or "",
                model=r["model"] or "",
                metadata=r.get("metadata", {}),
            )
            for r in rows
        ]

    def get_history_rows(self, limit: int = 50) -> list[dict[str, Any]]:
        return self.store.get_messages(self.active_conversation_id, limit=limit)

    def delete_message(self, message_id: int) -> None:
        self.store.delete_message(message_id)

    def clear_history(self) -> None:
        self.store.clear_conversation(self.active_conversation_id)

    def set_preference(self, key: str, value: str) -> None:
        self.store.set_preference(key, value)

    def get_preference(self, key: str, default: str = "") -> str:
        return self.store.get_preference(key, default)

    def list_preferences(self) -> list[dict[str, Any]]:
        return self.store.list_preferences()

    def delete_preference(self, key: str) -> None:
        self.store.delete_preference(key)

    def list_frequent_apps(self) -> list[dict[str, Any]]:
        return self.store.list_frequent_apps()

    def delete_frequent_app(self, app_name: str) -> None:
        self.store.delete_frequent_app(app_name)

    def upsert_custom_command(
        self, trigger_phrase: str, action_type: str, action_payload: str, description: str = ""
    ) -> None:
        self.store.upsert_custom_command(trigger_phrase, action_type, action_payload, description)

    def list_custom_commands(self) -> list[dict[str, Any]]:
        return self.store.list_custom_commands()

    def find_custom_command(self, text: str) -> dict[str, Any] | None:
        return self.store.find_custom_command(text)

    def delete_custom_command(self, command_id: int) -> None:
        self.store.delete_custom_command(command_id)

    def build_memory_context(self) -> str:
        prefs = self.list_preferences()
        apps = self.list_frequent_apps()[:5]
        cmds = self.list_custom_commands()[:8]
        parts: list[str] = []
        if prefs:
            pref_str = "; ".join(f"{p['key']}={p['value']}" for p in prefs[:15])
            parts.append(f"User Preferences: {pref_str}")
        if apps:
            app_str = ", ".join(f"{a['app_name']} ({a['launch_count']}x)" for a in apps)
            parts.append(f"Frequently Used Apps: {app_str}")
        if cmds:
            cmd_str = ", ".join(f"'{c['trigger_phrase']}' -> {c['action_type']}" for c in cmds)
            parts.append(f"Custom Commands: {cmd_str}")
        return "\n".join(parts)
