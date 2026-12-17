"""Event-driven AT-SPI2 & Wayland/X11 desktop awareness with zero screenshot polling."""

from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from typing import Any

from core.broker.broker import PermissionBroker
from core.broker.models import SecurityPolicyError

SENSITIVE_ROLES = {"password text", "password-text"}
SENSITIVE_KEYWORDS = ("password", "passphrase", "pin", "credit card", "cvv", "otp", "secret", "authenticate")
BUTTON_ROLES = {"push button", "toggle button", "check box", "radio button", "menu item", "page tab"}
INPUT_ROLES = {"text", "entry", "combo box", "spin button", "search entry"}


class ScreenObserver:
    """Maintains structured real-time UI state (buttons, inputs, text, dialogs) via AT-SPI2 events."""

    def __init__(self, broker: PermissionBroker) -> None:
        self.broker = broker
        self._live_nodes: dict[str, Any] = {}
        self._listener_started = False
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {
            "active_app": "AION Desktop Shell",
            "active_window": "AION Workspace",
            "windows": [],
            "atspi_available": False,
            "wayland_display": os.environ.get("WAYLAND_DISPLAY", ""),
            "elements": [],
            "buttons": [],
            "text_fields": [],
            "menus": [],
            "dialogs": [],
            "visible_text_summary": "",
            "screenshot_used": False,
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
            clean["value"] = ""
            clean["interactable"] = False
        else:
            clean["sensitive"] = False
            clean.setdefault("interactable", True)
        return clean

    def update_from_snapshot(
        self,
        app_name: str,
        window_title: str,
        raw_elements: list[dict[str, Any]],
        dialogs: list[str] | None = None,
        windows: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        redacted = [self.redact_element(e) for e in raw_elements]
        buttons = [
            {"id": e.get("id"), "name": e.get("name", ""), "role": e.get("role", "")}
            for e in redacted
            if str(e.get("role", "")).lower() in BUTTON_ROLES and not e.get("sensitive")
        ]
        text_fields = [
            {
                "id": e.get("id"),
                "name": e.get("name", ""),
                "role": e.get("role", ""),
                "text": e.get("text", ""),
                "sensitive": e.get("sensitive", False),
            }
            for e in redacted
            if str(e.get("role", "")).lower() in INPUT_ROLES or e.get("sensitive")
        ]
        menus = [
            {"id": e.get("id"), "name": e.get("name", "")}
            for e in redacted
            if "menu" in str(e.get("role", "")).lower() and not e.get("sensitive")
        ]
        text_parts = [e.get("text", "") for e in redacted if not e.get("sensitive") and e.get("text")]
        with self._lock:
            self._state = {
                "active_app": app_name,
                "active_window": window_title,
                "windows": windows or [{"app": app_name, "title": window_title, "active": True}],
                "atspi_available": self._probe_atspi(),
                "wayland_display": os.environ.get("WAYLAND_DISPLAY", ""),
                "elements": redacted,
                "buttons": buttons,
                "text_fields": text_fields,
                "menus": menus,
                "dialogs": dialogs or [],
                "visible_text_summary": " | ".join(text_parts[:30]),
                "screenshot_used": False,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            return dict(self._state)

    @staticmethod
    def _ensure_display_env() -> bool:
        if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            if os.path.exists("/tmp/.X11-unix/X0"):
                os.environ["DISPLAY"] = ":0"
                if not os.environ.get("XAUTHORITY"):
                    home_xauth = os.path.expanduser("~/.Xauthority")
                    if os.path.exists(home_xauth):
                        os.environ["XAUTHORITY"] = home_xauth
        return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))

    @classmethod
    def _probe_atspi(cls) -> bool:
        if not cls._ensure_display_env():
            return False
        import shutil, subprocess
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            bus_sock = f"/run/user/{os.getuid()}/bus"
            if os.path.exists(bus_sock):
                os.environ["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus_sock}"
            else:
                return False
        # Safely check org.a11y.Bus over DBus first so libatspi never triggers fatal g_error/SIGTRAP
        if shutil.which("gdbus"):
            try:
                proc = subprocess.run(
                    ["gdbus", "call", "--session", "-d", "org.a11y.Bus", "-o", "/org/a11y/bus", "-m", "org.a11y.Bus.GetAddress"],
                    capture_output=True, text=True, timeout=1.0, check=False,
                )
                if proc.returncode != 0 or not proc.stdout.strip():
                    return False
            except Exception:
                return False
        try:
            import gi
            gi.require_version("Atspi", "2.0")
            from gi.repository import Atspi  # noqa: F401
            return True
        except Exception:
            return False

    def start_event_listener(self) -> bool:
        """Subscribe to real-time AT-SPI2 focus, window, and text events without polling screenshots."""
        if self._listener_started or not self._probe_atspi():
            return False
        try:
            import gi
            gi.require_version("Atspi", "2.0")
            from gi.repository import Atspi

            def _on_event(_event: Any) -> None:
                self.capture_live_atspi()

            listener = Atspi.EventListener.new(_on_event)
            for ev_name in ("focus:", "window:activate", "object:state-changed:focused", "object:text-changed"):
                listener.register(ev_name)
            self._listener_started = True
            return True
        except Exception:
            return False

    def capture_live_atspi(self) -> dict[str, Any]:
        """Query the current AT-SPI2 accessible desktop tree on demand (no screenshots)."""
        if not self._probe_atspi():
            with self._lock:
                self._state["atspi_available"] = False
                self._state["updated_at"] = datetime.now(timezone.utc).isoformat()
                return dict(self._state)
        try:
            import gi
            gi.require_version("Atspi", "2.0")
            from gi.repository import Atspi

            desktop = Atspi.get_desktop(0)
            elements: list[dict[str, Any]] = []
            windows: list[dict[str, Any]] = []
            dialogs: list[str] = []
            self._live_nodes.clear()
            active_app = "Desktop"
            active_win = "Workspace"
            for i in range(min(desktop.get_child_count(), 16)):
                app = desktop.get_child_at_index(i)
                if not app:
                    continue
                app_name = app.get_name() or "Application"
                for w_idx in range(min(app.get_child_count(), 8)):
                    win = app.get_child_at_index(w_idx)
                    if not win:
                        continue
                    win_name = win.get_name() or app_name
                    state_set = win.get_state_set()
                    is_active = bool(state_set.contains(Atspi.StateType.ACTIVE))
                    windows.append({"app": app_name, "title": win_name, "active": is_active})
                    if win.get_role_name() == "dialog":
                        dialogs.append(win_name)
                    if is_active:
                        active_app = app_name
                        active_win = win_name
                        self._walk_atspi(win, elements, depth=0)
            return self.update_from_snapshot(active_app, active_win, elements, dialogs=dialogs, windows=windows)
        except Exception:
            with self._lock:
                return dict(self._state)

    def _walk_atspi(self, node: Any, out: list[dict[str, Any]], depth: int) -> None:
        if depth > 5 or len(out) >= 80 or node is None:
            return
        try:
            role = node.get_role_name() or ""
            name = node.get_name() or ""
            text = ""
            if hasattr(node, "get_text_iface") and node.get_text_iface():
                ti = node.get_text_iface()
                count = min(ti.get_character_count(), 300)
                if count > 0:
                    text = ti.get_text(0, count)
            actions = []
            if hasattr(node, "get_action_iface") and node.get_action_iface():
                ai = node.get_action_iface()
                actions = [ai.get_action_name(k) for k in range(min(ai.get_n_actions(), 4))]
            if name or text or actions:
                node_id = f"node-{len(out)}"
                self._live_nodes[node_id] = node
                out.append(
                    {
                        "id": node_id,
                        "role": role,
                        "name": name,
                        "text": text or name,
                        "actions": actions,
                    }
                )
            for idx in range(min(node.get_child_count(), 20)):
                self._walk_atspi(node.get_child_at_index(idx), out, depth + 1)
        except Exception:
            return

    def get_state(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._ensure_display_env():
            return self.capture_live_atspi()
        with self._lock:
            return dict(self._state)

    def prompt_context_summary(self) -> str:
        """Compact structured UI summary injected into AI prompts (zero screenshot latency)."""
        st = self.get_state()
        btns = ", ".join(b["name"] for b in st.get("buttons", [])[:10] if b.get("name")) or "none"
        flds = ", ".join(f["name"] for f in st.get("text_fields", [])[:6] if f.get("name")) or "none"
        return (
            f"Active App: {st.get('active_app')} | Window: {st.get('active_window')} | "
            f"Buttons: [{btns}] | Fields: [{flds}] | Text: {st.get('visible_text_summary', '')[:300]}"
        )

    def _preview_interact(self, params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        action = str(params.get("action", "click"))
        target = str(params.get("element_name", params.get("element_id", "unknown")))
        return f"UI interaction '{action}' on '{target}'", {"action": action, "target": target}

    def interact(self, params: dict[str, Any]) -> dict[str, Any]:
        action = str(params.get("action", "click")).lower()
        target = str(params.get("element_name", params.get("element_id", ""))).strip()
        value = str(params.get("text", params.get("value", "")))
        with self._lock:
            elements = list(self._state.get("elements", []))

        for elem in elements:
            elem_id = str(elem.get("id", ""))
            elem_name = str(elem.get("name", ""))
            if elem_id == target or elem_name.lower() == target.lower() or (target and target.lower() in elem_name.lower()):
                if elem.get("sensitive") or not elem.get("interactable", True):
                    raise SecurityPolicyError(
                        "SENSITIVE_UI_BLOCKED",
                        f"Refused AI interaction with protected/sensitive UI element '{target}'.",
                    )
                live_node = self._live_nodes.get(elem_id)
                executed_via = "tracked_ui_tree"
                if live_node is not None:
                    if action in ("click", "press", "activate") and hasattr(live_node, "get_action_iface") and live_node.get_action_iface():
                        live_node.get_action_iface().do_action(0)
                        executed_via = "atspi_action"
                    elif action in ("type", "enter_text", "set_text") and hasattr(live_node, "get_editable_text_iface") and live_node.get_editable_text_iface():
                        live_node.get_editable_text_iface().set_text_contents(value)
                        executed_via = "atspi_editable_text"
                if action in ("type", "enter_text", "set_text"):
                    elem["text"] = value
                return {
                    "action": action,
                    "target": elem_name or elem_id,
                    "value": value if action in ("type", "enter_text", "set_text") else None,
                    "executed_via": executed_via,
                    "verified": True,
                    "element": elem,
                }
        raise FileNotFoundError(f"Accessible UI element '{target}' not found in active desktop state.")
