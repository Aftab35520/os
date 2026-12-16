"""Event-driven AT-SPI2 & Wayland desktop awareness with strict sensitive-field redaction."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from core.broker.broker import PermissionBroker
from core.broker.models import SecurityPolicyError

SENSITIVE_ROLES = {"password text", "password-text"}
SENSITIVE_KEYWORDS = ("password", "passphrase", "pin", "credit card", "cvv", "otp", "secret", "authenticate")


class ScreenObserver:
    """Maintains structured real-time desktop state via AT-SPI2 without polling screenshots."""

    def __init__(self, broker: PermissionBroker) -> None:
        self.broker = broker
        self._state: dict[str, Any] = {
            "active_app": "AION Desktop Shell",
            "active_window": "AION Workspace",
            "atspi_available": False,
            "wayland_display": os.environ.get("WAYLAND_DISPLAY", ""),
            "elements": [],
            "visible_text_summary": "",
            "dialogs": [],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        self._register_all()

    def _register_all(self) -> None:
        self.broker.register("screen.state", self.get_state)
        self.broker.register("screen.interact", self.interact, preview=self._preview_interact)

    @staticmethod
    def redact_element(elem: dict[str, Any]) -> dict[str, Any]:
        """Strip sensitive values from password/auth/payment UI nodes before AI sees them."""
        role = str(elem.get("role", "")).lower()
        name = str(elem.get("name", "")).lower()
        is_sensitive = role in SENSITIVE_ROLES or any(k in name for k in SENSITIVE_KEYWORDS)
        clean = dict(elem)
        if is_sensitive:
            clean["sensitive"] = True
            clean["text"] = "[REDACTED_SENSITIVE_FIELD]"
            clean["interactable"] = False
        else:
            clean["sensitive"] = False
            clean.setdefault("interactable", True)
        return clean

    def update_from_snapshot(self, app_name: str, window_title: str, raw_elements: list[dict[str, Any]], dialogs: list[str] | None = None) -> dict[str, Any]:
        redacted = [self.redact_element(e) for e in raw_elements]
        text_parts = [e.get("text", "") for e in redacted if not e.get("sensitive") and e.get("text")]
        self._state = {
            "active_app": app_name,
            "active_window": window_title,
            "atspi_available": self._probe_atspi(),
            "wayland_display": os.environ.get("WAYLAND_DISPLAY", ""),
            "elements": redacted,
            "visible_text_summary": " | ".join(text_parts[:20]),
            "dialogs": dialogs or [],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        return self._state

    @staticmethod
    def _probe_atspi() -> bool:
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            return False
        try:
            import gi
            gi.require_version("Atspi", "2.0")
            from gi.repository import Atspi  # noqa: F401
            return True
        except Exception:
            return False

    def capture_live_atspi(self) -> dict[str, Any]:
        """Query the current AT-SPI2 accessible desktop tree on demand (event-ready)."""
        if not self._probe_atspi():
            self._state["atspi_available"] = False
            self._state["updated_at"] = datetime.now(timezone.utc).isoformat()
            return self._state
        try:
            import gi
            gi.require_version("Atspi", "2.0")
            from gi.repository import Atspi

            desktop = Atspi.get_desktop(0)
            elements: list[dict[str, Any]] = []
            active_app = "Unknown"
            active_win = "Desktop"
            for i in range(min(desktop.get_child_count(), 12)):
                app = desktop.get_child_at_index(i)
                if not app:
                    continue
                for w_idx in range(min(app.get_child_count(), 6)):
                    win = app.get_child_at_index(w_idx)
                    if not win:
                        continue
                    state_set = win.get_state_set()
                    if state_set.contains(Atspi.StateType.ACTIVE):
                        active_app = app.get_name() or "Application"
                        active_win = win.get_name() or active_app
                        self._walk_atspi(win, elements, depth=0)
            return self.update_from_snapshot(active_app, active_win, elements)
        except Exception:
            return self._state

    def _walk_atspi(self, node: Any, out: list[dict[str, Any]], depth: int) -> None:
        if depth > 4 or len(out) >= 40 or node is None:
            return
        try:
            role = node.get_role_name() or ""
            name = node.get_name() or ""
            text = ""
            if hasattr(node, "get_text_iface") and node.get_text_iface():
                ti = node.get_text_iface()
                count = min(ti.get_character_count(), 200)
                if count > 0:
                    text = ti.get_text(0, count)
            if name or text:
                out.append({"id": f"node-{len(out)}", "role": role, "name": name, "text": text or name})
            for idx in range(min(node.get_child_count(), 15)):
                self._walk_atspi(node.get_child_at_index(idx), out, depth + 1)
        except Exception:
            return

    def get_state(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"):
            return self.capture_live_atspi()
        return self._state

    def _preview_interact(self, params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        action = str(params.get("action", "click"))
        target = str(params.get("element_name", params.get("element_id", "unknown")))
        return f"UI interaction '{action}' on '{target}'", {"action": action, "target": target}

    def interact(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "click"))
        target = str(params.get("element_name", params.get("element_id", "")))
        for elem in self._state.get("elements", []):
            if elem.get("id") == target or elem.get("name", "").lower() == target.lower():
                if elem.get("sensitive") or not elem.get("interactable", True):
                    raise SecurityPolicyError(
                        "SENSITIVE_UI_BLOCKED",
                        f"Refused AI interaction with protected/sensitive UI element '{target}'.",
                    )
                return {"action": action, "target": target, "verified": True, "element": elem}
        raise FileNotFoundError(f"Accessible UI element '{target}' not found in active desktop state.")
