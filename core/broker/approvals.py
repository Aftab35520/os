"""Single-use, parameter-bound interactive approval tokens."""

from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from core.broker.models import ApprovalTicket, SecurityPolicyError
from core.broker.policy import PolicyEngine


class ApprovalStore:
    """Manages pending user confirmations for destructive or consequential operations."""

    def __init__(self, db_path: str | Path, ttl_seconds: int = 300) -> None:
        self.db_path = Path(db_path)
        self.ttl_seconds = ttl_seconds
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS approvals (
                    token_id TEXT PRIMARY KEY,
                    capability TEXT NOT NULL,
                    params_hash TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    preview_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
                """
            )

    def create_ticket(
        self, capability: str, params: dict[str, Any], summary: str, preview: dict[str, Any] | None = None
    ) -> ApprovalTicket:
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=self.ttl_seconds)
        token_id = secrets.token_urlsafe(24)
        params_hash = PolicyEngine.hash_params(capability, params)
        preview_obj = preview or {}
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO approvals (
                    token_id, capability, params_hash, summary, preview_json,
                    status, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    token_id,
                    capability,
                    params_hash,
                    summary,
                    json.dumps(preview_obj, default=str),
                    now.isoformat(),
                    expires.isoformat(),
                ),
            )
        return ApprovalTicket(
            token_id=token_id,
            capability=capability,
            summary=summary,
            preview=preview_obj,
            expires_at=expires.isoformat(),
            status="pending",
        )

    def decide(self, token_id: str, approved: bool) -> ApprovalTicket:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE token_id = ?", (token_id,)).fetchone()
            if not row:
                raise SecurityPolicyError("APPROVAL_NOT_FOUND", "Approval token does not exist.")
            if row["status"] != "pending":
                raise SecurityPolicyError("APPROVAL_ALREADY_DECIDED", f"Approval token is {row['status']}.")
            if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
                conn.execute("UPDATE approvals SET status = 'expired' WHERE token_id = ?", (token_id,))
                raise SecurityPolicyError("APPROVAL_EXPIRED", "Approval token has expired.")
            new_status = "approved" if approved else "rejected"
            conn.execute("UPDATE approvals SET status = ? WHERE token_id = ?", (new_status, token_id))
        return ApprovalTicket(
            token_id=row["token_id"],
            capability=row["capability"],
            summary=row["summary"],
            preview=json.loads(row["preview_json"]),
            expires_at=row["expires_at"],
            status=new_status,
        )

    def verify_and_consume(self, token_id: str, capability: str, params: dict[str, Any]) -> None:
        expected_hash = PolicyEngine.hash_params(capability, params)
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE token_id = ?", (token_id,)).fetchone()
            if not row:
                raise SecurityPolicyError("INVALID_APPROVAL_TOKEN", "Approval token not found.")
            if row["status"] != "approved":
                raise SecurityPolicyError("APPROVAL_NOT_GRANTED", f"Approval token status is '{row['status']}'.")
            if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
                conn.execute("UPDATE approvals SET status = 'expired' WHERE token_id = ?", (token_id,))
                raise SecurityPolicyError("APPROVAL_EXPIRED", "Approval token has expired.")
            if row["capability"] != capability or row["params_hash"] != expected_hash:
                raise SecurityPolicyError(
                    "APPROVAL_MISMATCH",
                    "Approval token does not match the requested capability or parameters.",
                )
            conn.execute("UPDATE approvals SET status = 'consumed' WHERE token_id = ?", (token_id,))

    def list_pending(self) -> list[ApprovalTicket]:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                "UPDATE approvals SET status = 'expired' WHERE status = 'pending' AND expires_at < ?", (now_iso,)
            )
            rows = conn.execute("SELECT * FROM approvals WHERE status = 'pending' ORDER BY created_at DESC").fetchall()
        return [
            ApprovalTicket(
                token_id=r["token_id"],
                capability=r["capability"],
                summary=r["summary"],
                preview=json.loads(r["preview_json"]),
                expires_at=r["expires_at"],
                status="pending",
            )
            for r in rows
        ]
