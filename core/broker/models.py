"""Pydantic models and exceptions for the AION Permission Broker."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from pydantic import BaseModel, Field


class SecurityPolicyError(PermissionError):
    """Raised when an operation violates AION security policy."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


class CapabilityRequest(BaseModel):
    """Typed capability invocation sent to the Permission Broker."""

    capability: str = Field(..., min_length=3, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    caller_id: str = Field(default="aion-ai", min_length=1, max_length=64)
    approval_token: str | None = None


class ApprovalTicket(BaseModel):
    """Interactive user confirmation ticket for consequential actions."""

    token_id: str
    capability: str
    summary: str
    preview: dict[str, Any] = Field(default_factory=dict)
    expires_at: str
    status: Literal["pending", "approved", "rejected", "consumed", "expired"] = "pending"


class CapabilityResult(BaseModel):
    """Normalized result returned by the Permission Broker."""

    request_id: str
    status: Literal["ok", "denied", "approval_required", "error"]
    capability: str
    data: dict[str, Any] = Field(default_factory=dict)
    message: str = ""
    approval_ticket: ApprovalTicket | None = None
    rollback_id: str | None = None
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
