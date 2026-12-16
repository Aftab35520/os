"""System Settings Manager probing supported Linux interfaces + user preferences."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.broker.broker import PermissionBroker

DEFAULT_SETTINGS = {
    "theme": "dark",
    "accent": "#60a5fa",
    "language": "en",
    "voice_enabled": True,
    "mic_privacy_muted": False,
    "notifications_enabled": True,
    "wallpaper": "aion-nebula",
}


class SettingsManager:
    """Manages desktop preferences and probes real Linux network/audio/display capabilities."""

    def __init__(self, broker: PermissionBroker, config_path: str | Path = "/opt/aion/data/settings.json") -> None:
        self.broker = broker
        self.config_path = Path(config_path)
        self._register_all()

    def _register_all(self) -> None:
        self.broker.register("settings.get", self.get_settings)
        self.broker.register("settings.set", self.set_setting, preview=self._preview_set)

    def _load(self) -> dict[str, Any]:
        data = dict(DEFAULT_SETTINGS)
        if self.config_path.exists():
            try:
                data.update(json.loads(self.config_path.read_text(encoding="utf-8")))
            except Exception:
                pass
        return data

    def _save(self, data: dict[str, Any]) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        self.config_path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    @staticmethod
    def _probe_capabilities() -> dict[str, Any]:
        has_nm = shutil.which("nmcli") is not None
        has_bt = shutil.which("bluetoothctl") is not None
        has_wp = shutil.which("wpctl") is not None or shutil.which("pactl") is not None
        backlight_dirs = list(Path("/sys/class/backlight").glob("*")) if Path("/sys/class/backlight").exists() else []
        wifi_status = "unavailable (no NetworkManager/hardware)"
        if has_nm:
            proc = subprocess.run(["nmcli", "-t", "-f", "WIFI", "g"], capture_output=True, text=True, timeout=2, check=False)
            wifi_status = proc.stdout.strip() or "available"
        return {
            "wifi": {"supported": has_nm, "status": wifi_status},
            "bluetooth": {"supported": has_bt},
            "audio": {"supported": has_wp},
            "brightness": {"supported": bool(backlight_dirs), "devices": [d.name for d in backlight_dirs]},
            "timezone": Path("/etc/timezone").read_text(encoding="utf-8").strip() if Path("/etc/timezone").exists() else "UTC",
        }

    def get_settings(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"preferences": self._load(), "capabilities": self._probe_capabilities()}

    @staticmethod
    def _preview_set(params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        key = str(params.get("key", ""))
        val = params.get("value")
        return f"Update setting '{key}' to '{val}'", {"key": key, "value": val}

    def set_setting(self, params: dict[str, Any]) -> dict[str, Any]:
        key = str(params.get("key", "")).strip()
        if key not in DEFAULT_SETTINGS:
            raise ValueError(f"Unsupported or protected setting key '{key}'.")
        data = self._load()
        data[key] = params.get("value")
        self._save(data)
        return {"preferences": data, "updated": key}
