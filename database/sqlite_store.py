"""Thread-safe SQLite store for memory, conversations, usage, and audit logs."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from pathlib import Path
from typing import Any

from core.models import ChatMessage, ProviderUsageStats, utc_now_iso

logger = logging.getLogger("meeranvi.database")

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "meeranvi.db"


class SQLiteStore:
    """Manages all SQLite tables for MEERANVI AI."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path), check_same_thread=False, timeout=15.0
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA foreign_keys=ON;")
            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    provider TEXT DEFAULT '',
                    model TEXT DEFAULT '',
                    timestamp TEXT NOT NULL,
                    metadata_json TEXT DEFAULT '{}',
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS frequent_apps (
                    app_name TEXT PRIMARY KEY,
                    launch_count INTEGER NOT NULL DEFAULT 1,
                    last_used TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS custom_commands (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    trigger_phrase TEXT UNIQUE NOT NULL,
                    action_type TEXT NOT NULL,
                    action_payload TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    task_type TEXT NOT NULL,
                    input_tokens INTEGER DEFAULT 0,
                    output_tokens INTEGER DEFAULT 0,
                    cost_usd REAL DEFAULT 0.0,
                    latency_ms REAL DEFAULT 0.0,
                    success INTEGER NOT NULL DEFAULT 1,
                    error_msg TEXT DEFAULT '',
                    timestamp TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    target TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    reason TEXT DEFAULT '',
                    timestamp TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ── Conversations & Messages ──────────────────────────────────────────

    def get_or_create_default_conversation(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT id FROM conversations ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row:
                return int(row["id"])
            return self.create_conversation("Main Session")

    def create_conversation(self, title: str = "New Chat") -> int:
        now = utc_now_iso()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO conversations (title, created_at, updated_at) VALUES (?, ?, ?)",
                (title, now, now),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def add_message(self, conversation_id: int, msg: ChatMessage) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO messages (conversation_id, role, content, provider, model, timestamp, metadata_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    conversation_id,
                    msg.role,
                    msg.content,
                    msg.provider,
                    msg.model,
                    msg.timestamp,
                    json.dumps(msg.metadata),
                ),
            )
            self._conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (msg.timestamp, conversation_id),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def get_messages(
        self, conversation_id: int, limit: int = 50
    ) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, conversation_id, role, content, provider, model, timestamp, metadata_json
                FROM messages
                WHERE conversation_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (conversation_id, limit),
            ).fetchall()
        result = []
        for r in reversed(rows):
            item = dict(r)
            try:
                item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
            except Exception:
                item["metadata"] = {}
            result.append(item)
        return result

    def search_messages(self, query: str, limit: int = 30) -> list[dict[str, Any]]:
        pattern = f"%{query}%"
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, conversation_id, role, content, provider, model, timestamp
                FROM messages
                WHERE content LIKE ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (pattern, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_message(self, message_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))
            self._conn.commit()

    def clear_conversation(self, conversation_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM messages WHERE conversation_id = ?", (conversation_id,)
            )
            self._conn.commit()

    # ── Preferences ───────────────────────────────────────────────────────

    def set_preference(self, key: str, value: str) -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO preferences (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key.strip(), value.strip(), now),
            )
            self._conn.commit()

    def get_preference(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM preferences WHERE key = ?", (key.strip(),)
            ).fetchone()
        return str(row["value"]) if row else default

    def list_preferences(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT key, value, updated_at FROM preferences ORDER BY key ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_preference(self, key: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM preferences WHERE key = ?", (key,))
            self._conn.commit()

    # ── Frequent Apps ─────────────────────────────────────────────────────

    def record_app_launch(self, app_name: str) -> None:
        now = utc_now_iso()
        clean = app_name.strip().lower()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO frequent_apps (app_name, launch_count, last_used)
                VALUES (?, 1, ?)
                ON CONFLICT(app_name) DO UPDATE SET
                    launch_count = frequent_apps.launch_count + 1,
                    last_used = excluded.last_used
                """,
                (clean, now),
            )
            self._conn.commit()

    def list_frequent_apps(self, limit: int = 15) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT app_name, launch_count, last_used
                FROM frequent_apps
                ORDER BY launch_count DESC, last_used DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_frequent_app(self, app_name: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM frequent_apps WHERE app_name = ?", (app_name,)
            )
            self._conn.commit()

    # ── Custom Commands ───────────────────────────────────────────────────

    def upsert_custom_command(
        self,
        trigger_phrase: str,
        action_type: str,
        action_payload: str,
        description: str = "",
    ) -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO custom_commands (trigger_phrase, action_type, action_payload, description, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(trigger_phrase) DO UPDATE SET
                    action_type = excluded.action_type,
                    action_payload = excluded.action_payload,
                    description = excluded.description
                """,
                (
                    trigger_phrase.strip().lower(),
                    action_type.strip(),
                    action_payload.strip(),
                    description.strip(),
                    now,
                ),
            )
            self._conn.commit()

    def list_custom_commands(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, trigger_phrase, action_type, action_payload, description, created_at "
                "FROM custom_commands ORDER BY trigger_phrase ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def find_custom_command(self, text: str) -> dict[str, Any] | None:
        lowered = text.strip().lower()
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, trigger_phrase, action_type, action_payload, description FROM custom_commands"
            ).fetchall()
        for r in rows:
            if r["trigger_phrase"] == lowered:
                return dict(r)
        return None

    def delete_custom_command(self, command_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM custom_commands WHERE id = ?", (command_id,)
            )
            self._conn.commit()

    # ── API Usage & Cost Tracking ─────────────────────────────────────────

    def record_api_usage(
        self,
        provider: str,
        model: str,
        task_type: str,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cost_usd: float = 0.0,
        latency_ms: float = 0.0,
        success: bool = True,
        error_msg: str = "",
    ) -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO api_usage
                (provider, model, task_type, input_tokens, output_tokens, cost_usd, latency_ms, success, error_msg, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    provider,
                    model,
                    task_type,
                    input_tokens,
                    output_tokens,
                    cost_usd,
                    latency_ms,
                    1 if success else 0,
                    error_msg[:500],
                    now,
                ),
            )
            self._conn.commit()

    def get_usage_summary(self) -> list[ProviderUsageStats]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT
                    provider,
                    COUNT(*) AS requests,
                    SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END) AS failures,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COALESCE(SUM(cost_usd), 0.0) AS estimated_cost_usd,
                    MAX(timestamp) AS last_used
                FROM api_usage
                GROUP BY provider
                ORDER BY provider ASC
                """
            ).fetchall()
            stats = []
            for r in rows:
                err_row = self._conn.execute(
                    """
                    SELECT error_msg FROM api_usage
                    WHERE provider = ? AND success = 0
                    ORDER BY id DESC LIMIT 1
                    """,
                    (r["provider"],),
                ).fetchone()
                stats.append(
                    ProviderUsageStats(
                        provider=r["provider"],
                        requests=int(r["requests"]),
                        failures=int(r["failures"] or 0),
                        input_tokens=int(r["input_tokens"]),
                        output_tokens=int(r["output_tokens"]),
                        estimated_cost_usd=float(r["estimated_cost_usd"]),
                        last_used=str(r["last_used"] or ""),
                        last_error=str(err_row["error_msg"]) if err_row else "",
                    )
                )
        return stats

    # ── Audit Logs ────────────────────────────────────────────────────────

    def record_audit(
        self,
        action: str,
        target: str,
        decision: str,
        risk_level: str,
        reason: str = "",
    ) -> None:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO audit_logs (action, target, decision, risk_level, reason, timestamp)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (action, target[:400], decision, risk_level, reason[:500], now),
            )
            self._conn.commit()

    def list_audit_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, action, target, decision, risk_level, reason, timestamp
                FROM audit_logs
                ORDER BY id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
