"""OS-aware security policy enforcement and path canonicalization."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any
import yaml

from core.broker.models import SecurityPolicyError

PACKAGE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9+.-]{1,63}$")
FORBIDDEN_PARAM_KEYS = {"shell", "command", "cmd", "bash", "sh", "sudo", "raw_exec", "eval"}


class PolicyEngine:
    """Enforces capability allowlists, path containment, and protected-path blocks."""

    def __init__(self, policy_path: str | Path = "/opt/aion/config/policy.yaml") -> None:
        self.policy_path = Path(policy_path)
        with self.policy_path.open("r", encoding="utf-8") as fh:
            raw = yaml.safe_load(fh)
        self.raw = raw
        sec = raw.get("security", {})

        self.protected_paths: list[Path] = [
            Path(os.path.abspath(p)) for p in sec.get("protected_paths", [])
        ]
        self.sensitive_segments: tuple[str, ...] = tuple(
            s.lower() for s in sec.get("sensitive_path_segments", [])
        )
        self.allowed_roots: list[Path] = [
            Path(os.path.realpath(os.path.expanduser(p)))
            for p in sec.get("allowed_roots", [])
        ]
        self.trash_dir = Path(os.path.realpath(os.path.expanduser(sec.get("trash_dir", "~/.local/share/Trash/aion"))))
        self.allowed_capabilities: set[str] = set(sec.get("allowed_capabilities", []))
        self.approval_required: set[str] = set(sec.get("approval_required", []))
        self.approval_ttl_seconds: int = int(raw.get("broker", {}).get("approval_ttl_seconds", 300))

    def ensure_allowed_roots_exist(self) -> None:
        """Create default allowed user folders if missing (never touches system dirs)."""
        for root in self.allowed_roots:
            if not self._matches_protected(root):
                root.mkdir(parents=True, exist_ok=True)
        self.trash_dir.mkdir(parents=True, exist_ok=True)

    def _matches_protected(self, candidate: Path) -> bool:
        for prot in self.protected_paths:
            if candidate == prot or candidate.is_relative_to(prot):
                return True
        return False

    def _has_sensitive_segment(self, candidate: Path) -> str | None:
        for part in candidate.parts:
            low = part.lower()
            for marker in self.sensitive_segments:
                if marker.startswith(".") and len(marker) > 1:
                    if low == marker or low.endswith(marker):
                        return marker
                elif low == marker:
                    return marker
        return None

    def resolve_safe_path(self, raw_path: Any) -> Path:
        """Validate and canonicalize a filesystem path against protected and allowed rules."""
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise SecurityPolicyError("INVALID_PATH", "Path must be a non-empty string.")
        if "\x00" in raw_path:
            raise SecurityPolicyError("INVALID_PATH", "Null byte rejected in path.")
        if raw_path.startswith("~root") or (raw_path.startswith("~") and len(raw_path) > 1 and raw_path[1] != "/"):
            raise SecurityPolicyError("FORBIDDEN_USER_EXPANSION", "Arbitrary user home expansion is blocked.")

        expanded = os.path.expanduser(raw_path.strip())
        lexical = Path(os.path.abspath(expanded))
        resolved = Path(os.path.realpath(expanded))

        for check_path in (lexical, resolved):
            if self._matches_protected(check_path):
                raise SecurityPolicyError(
                    "PROTECTED_PATH_DENIED",
                    f"Access to protected system path '{check_path}' is strictly forbidden.",
                )
            sensitive = self._has_sensitive_segment(check_path)
            if sensitive:
                raise SecurityPolicyError(
                    "SENSITIVE_PATH_DENIED",
                    f"Access to sensitive path segment '{sensitive}' is forbidden.",
                )

        if not any(resolved == root or resolved.is_relative_to(root) for root in self.allowed_roots):
            raise SecurityPolicyError(
                "OUTSIDE_ALLOWLIST",
                f"Path '{resolved}' is outside AION permitted user directories.",
            )
        return resolved

    def validate_capability(self, capability: str, params: dict[str, Any]) -> None:
        """Ensure capability is explicitly registered and parameters contain no shell vectors."""
        if capability not in self.allowed_capabilities:
            raise SecurityPolicyError(
                "CAPABILITY_DENIED",
                f"Capability '{capability}' is not permitted by AION policy.",
            )
        for key in params:
            if key.lower() in FORBIDDEN_PARAM_KEYS:
                raise SecurityPolicyError(
                    "SHELL_EXECUTION_FORBIDDEN",
                    f"Forbidden execution parameter '{key}' rejected.",
                )
        if capability in {"app.install", "app.uninstall"}:
            pkg = params.get("package", "")
            if not isinstance(pkg, str) or not PACKAGE_NAME_RE.match(pkg):
                raise SecurityPolicyError(
                    "INVALID_PACKAGE_NAME",
                    "Package name must match trusted repository naming rules.",
                )

    def requires_approval(self, capability: str) -> bool:
        return capability in self.approval_required

    @staticmethod
    def hash_params(capability: str, params: dict[str, Any]) -> str:
        payload = json.dumps({"capability": capability, "params": params}, sort_keys=True, default=str)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()
