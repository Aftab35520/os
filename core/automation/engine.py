"""Multi-step task automation engine with plans, cancellation, confirmation, and history."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.broker.broker import PermissionBroker
from core.broker.models import CapabilityRequest


class TaskAutomationEngine:
    """Executes multi-step capability workflows strictly through the PermissionBroker."""

    def __init__(self, broker: PermissionBroker, db_path: str | Path = "/opt/aion/data/aion.db") -> None:
        self.broker = broker
        self.db_path = Path(db_path)
        self._cancelled: set[str] = set()
        self._init_db()

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS task_executions (
                    task_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    steps_json TEXT NOT NULL,
                    results_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def create_plan(self, title: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
        task_id = f"task-{uuid.uuid4().hex[:10]}"
        now = datetime.now(timezone.utc).isoformat()
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO task_executions (task_id, title, status, steps_json, results_json, created_at, updated_at)
                VALUES (?, ?, 'planned', ?, '[]', ?, ?)
                """,
                (task_id, title, json.dumps(steps), now, now),
            )
        return {"task_id": task_id, "title": title, "status": "planned", "steps": steps, "results": []}

    def cancel_task(self, task_id: str) -> dict[str, Any]:
        self._cancelled.add(task_id)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE task_executions SET status = 'cancelled', updated_at = ? WHERE task_id = ?",
                (datetime.now(timezone.utc).isoformat(), task_id),
            )
        return {"task_id": task_id, "status": "cancelled"}

    def run_task(self, task_id: str, approval_tokens: dict[int, str] | None = None) -> dict[str, Any]:
        tokens = approval_tokens or {}
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM task_executions WHERE task_id = ?", (task_id,)).fetchone()
            if not row:
                raise FileNotFoundError(f"Task '{task_id}' not found.")
            steps: list[dict[str, Any]] = json.loads(row["steps_json"])

        results: list[dict[str, Any]] = []
        final_status = "completed"
        for idx, step in enumerate(steps):
            if task_id in self._cancelled:
                final_status = "cancelled"
                break
            res = self.broker.execute(
                CapabilityRequest(
                    capability=step["capability"],
                    params=step.get("params", {}),
                    caller_id="aion-taskd",
                    approval_token=tokens.get(idx),
                )
            )
            results.append({"step": idx, "capability": step["capability"], "result": res.model_dump()})
            if res.status == "approval_required":
                final_status = "waiting_approval"
                break
            if res.status in ("denied", "error"):
                final_status = "failed"
                break

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "UPDATE task_executions SET status = ?, results_json = ?, updated_at = ? WHERE task_id = ?",
                (final_status, json.dumps(results), datetime.now(timezone.utc).isoformat(), task_id),
            )
        return {"task_id": task_id, "status": final_status, "steps": steps, "results": results}

    def history(self, limit: int = 20) -> list[dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT * FROM task_executions ORDER BY created_at DESC LIMIT ?", (max(1, min(limit, 100)),)
            ).fetchall()
        return [
            {
                "task_id": r["task_id"],
                "title": r["title"],
                "status": r["status"],
                "steps": json.loads(r["steps_json"]),
                "results": json.loads(r["results_json"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
