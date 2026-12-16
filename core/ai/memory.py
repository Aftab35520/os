"""SQLite conversation memory and user context persistence for AION AI."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class AIMemoryStore:
    def __init__(self, db_path: str | Path = "/opt/aion/data/ai_memory/memory.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    intent TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )

    def add_message(self, role: str, content: str, intent: str = "") -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO messages (role, content, intent, created_at) VALUES (?, ?, ?, ?)",
                (role, content, intent, datetime.now(timezone.utc).isoformat()),
            )

    def recent(self, limit: int = 30) -> list[dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT id, role, content, intent, created_at FROM messages ORDER BY id DESC LIMIT ?",
                (max(1, min(limit, 100)),),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]
