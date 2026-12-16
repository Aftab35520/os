"""Central AION Permission Broker orchestrating authorization, approvals, and execution."""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any, Callable

from core.broker.approvals import ApprovalStore
from core.broker.audit import AuditLogger
from core.broker.models import CapabilityRequest, CapabilityResult, SecurityPolicyError
from core.broker.policy import PolicyEngine
from core.broker.rollback import RollbackJournal


HandlerFn = Callable[[dict[str, Any]], dict[str, Any]]
PreviewFn = Callable[[dict[str, Any]], tuple[str, dict[str, Any]]]


class PermissionBroker:
    """Enforces AION security policy independently of the AI engine."""

    def __init__(self, policy_path: str | Path = "/opt/aion/config/policy.yaml") -> None:
        self.policy = PolicyEngine(policy_path)
        self.policy.ensure_allowed_roots_exist()
        broker_cfg = self.policy.raw.get("broker", {})
        db_path = broker_cfg.get("db_path", "/opt/aion/data/aion.db")
        audit_jsonl = broker_cfg.get("audit_jsonl", "/opt/aion/logs/audit.jsonl")
        self.audit = AuditLogger(db_path=db_path, jsonl_path=audit_jsonl)
        self.approvals = ApprovalStore(db_path=db_path, ttl_seconds=self.policy.approval_ttl_seconds)
        self.rollback = RollbackJournal(db_path=db_path, policy=self.policy)
        self._handlers: dict[str, HandlerFn] = {}
        self._previews: dict[str, PreviewFn] = {}
        self.register("fs.rollback", self._handle_rollback)

    def register(self, capability: str, handler: HandlerFn, preview: PreviewFn | None = None) -> None:
        self._handlers[capability] = handler
        if preview is not None:
            self._previews[capability] = preview

    def _handle_rollback(self, params: dict[str, Any]) -> dict[str, Any]:
        rollback_id = str(params.get("rollback_id", ""))
        return self.rollback.execute_rollback(rollback_id)

    def execute(self, req: CapabilityRequest, caller_uid: int | None = None) -> CapabilityResult:
        request_id = f"req-{uuid.uuid4().hex[:12]}"
        uid = os.getuid() if caller_uid is None else caller_uid
        cap = req.capability
        params = req.params

        try:
            self.policy.validate_capability(cap, params)
            if cap not in self._handlers:
                raise SecurityPolicyError("HANDLER_MISSING", f"No manager registered for '{cap}'.")

            if self.policy.requires_approval(cap):
                if not req.approval_token:
                    summary = f"Approve '{cap}' operation"
                    preview_data: dict[str, Any] = {"params": params}
                    if cap in self._previews:
                        summary, preview_data = self._previews[cap](params)
                    ticket = self.approvals.create_ticket(cap, params, summary, preview_data)
                    self.audit.record(
                        request_id=request_id,
                        caller_id=req.caller_id,
                        caller_uid=uid,
                        capability=cap,
                        decision="pending_approval",
                        reason=summary,
                        params=params,
                        approval_token_id=ticket.token_id,
                    )
                    return CapabilityResult(
                        request_id=request_id,
                        status="approval_required",
                        capability=cap,
                        data=preview_data,
                        message=summary,
                        approval_ticket=ticket,
                    )
                self.approvals.verify_and_consume(req.approval_token, cap, params)

            result_data = self._handlers[cap](params)
            rollback_id = result_data.pop("_rollback_id", None)
            self.audit.record(
                request_id=request_id,
                caller_id=req.caller_id,
                caller_uid=uid,
                capability=cap,
                decision="allowed",
                reason="executed",
                params=params,
                approval_token_id=req.approval_token,
            )
            return CapabilityResult(
                request_id=request_id,
                status="ok",
                capability=cap,
                data=result_data,
                message="Operation completed.",
                rollback_id=rollback_id,
            )

        except SecurityPolicyError as exc:
            self.audit.record(
                request_id=request_id,
                caller_id=req.caller_id,
                caller_uid=uid,
                capability=cap,
                decision="denied",
                reason=f"{exc.code}: {exc}",
                params=params,
                approval_token_id=req.approval_token,
            )
            return CapabilityResult(
                request_id=request_id,
                status="denied",
                capability=cap,
                message=str(exc),
                data={"code": exc.code},
            )
        except Exception as exc:
            self.audit.record(
                request_id=request_id,
                caller_id=req.caller_id,
                caller_uid=uid,
                capability=cap,
                decision="error",
                reason=str(exc),
                params=params,
                approval_token_id=req.approval_token,
            )
            return CapabilityResult(
                request_id=request_id,
                status="error",
                capability=cap,
                message=str(exc),
            )
