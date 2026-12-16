"""Transaction recording and rollback support for reversible filesystem actions."""

from __future__ import annotations

import json
import shutil
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.broker.policy import PolicyEngine


class RollbackJournal:
    """Stores reversible file operations and executes safe policy-checked undo."""

    def __init__(self, db_path: str | Path, policy: PolicyEngine) -> None:
        self.db_path = Path(db_path)
        self.policy = policy
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rollback_transactions (
                    rollback_id TEXT PRIMARY KEY,
                    capability TEXT NOT NULL,
                    moves_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def record_moves(self, capability: str, moves: list[dict[str, str]]) -> str:
        """Record a list of {src, dst} moves so they can be inverted later."""
        rollback_id = f"rb-{uuid.uuid4().hex[:12]}"
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO rollback_transactions (rollback_id, capability, moves_json, status, created_at)
                VALUES (?, ?, ?, 'active', ?)
                """,
                (rollback_id, capability, json.dumps(moves), datetime.now(timezone.utc).isoformat()),
            )
        return rollback_id

    def execute_rollback(self, rollback_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM rollback_transactions WHERE rollback_id = ?", (rollback_id,)
            ).fetchone()
            if not row:
                raise ValueError(f"Rollback transaction '{rollback_id}' not found.")
            if row["status"] != "active":
                raise ValueError(f"Rollback transaction '{rollback_id}' already {row['status']}.")
            moves: list[dict[str, str]] = json.loads(row["moves_json"])

        restored: list[dict[str, str]] = []
        for item in reversed(moves):
            current_dst = Path(item["dst"])
            original_src = self.policy.resolve_safe_path(item["src"])
            if not (
                current_dst == self.policy.trash_dir
                or current_dst.is_relative_to(self.policy.trash_dir)
            ):
                current_dst = self.policy.resolve_safe_path(str(current_dst))
            if current_dst.exists():
                original_src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(current_dst), str(original_src))
                restored.append({"from": str(current_dst), "to": str(original_src)})

        with self._connect() as conn:
            conn.execute(
                "UPDATE rollback_transactions SET status = 'rolled_back' WHERE rollback_id = ?", (rollback_id,)
            )
        return {"rollback_id": rollback_id, "restored_count": len(restored), "restored": restored}
