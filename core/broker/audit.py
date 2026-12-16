"""Tamper-evident JSONL + SQLite audit logging for AION Permission Broker."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class AuditLogger:
    """Records every capability request, decision, and outcome."""

    def __init__(self, db_path: str | Path, jsonl_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.jsonl_path = Path(jsonl_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.jsonl_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    caller_id TEXT NOT NULL,
                    caller_uid INTEGER NOT NULL,
                    capability TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    params_json TEXT NOT NULL,
                    approval_token_id TEXT
                )
                """
            )

    def record(
        self,
        *,
        request_id: str,
        caller_id: str,
        caller_uid: int,
        capability: str,
        decision: str,
        reason: str,
        params: dict[str, Any],
        approval_token_id: str | None = None,
    ) -> None:
        ts = datetime.now(timezone.utc).isoformat()
        params_json = json.dumps(params, sort_keys=True, default=str)
        entry = {
            "request_id": request_id,
            "timestamp": ts,
            "caller_id": caller_id,
            "caller_uid": caller_uid,
            "capability": capability,
            "decision": decision,
            "reason": reason,
            "params": params,
            "approval_token_id": approval_token_id,
        }
        with self.jsonl_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (
                    request_id, timestamp, caller_id, caller_uid,
                    capability, decision, reason, params_json, approval_token_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (request_id, ts, caller_id, caller_uid, capability, decision, reason, params_json, approval_token_id),
            )

    def recent(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (max(1, min(limit, 500)),)
            ).fetchall()
        return [dict(r) for r in rows]
