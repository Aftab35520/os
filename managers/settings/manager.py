"""System Settings Manager probing & driving supported Linux/Cinnamon interfaces + preferences."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.broker.broker import PermissionBroker

DEFAULT_SETTINGS: dict[str, Any] = {
    "theme": "dark",
    "accent": "#0FB6A8",
    "language": "en",
    "voice_enabled": True,
    "mic_privacy_muted": False,
    "notifications_enabled": True,
    "wallpaper": "aion-dark-mesh",
    "power_profile": "balanced",
    "high_contrast": False,
    "night_light": False,
    "volume": 70,
    "brightness": 80,
}


class SettingsManager:
    """Manages desktop preferences and probes/applies real Linux/Cinnamon network/audio/display interfaces."""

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
        has_randr = shutil.which("xrandr") is not None or shutil.which("wlr-randr") is not None
        has_cinnamon = shutil.which("cinnamon") is not None
        has_gsettings = shutil.which("gsettings") is not None
        backlight_dirs = list(Path("/sys/class/backlight").glob("*")) if Path("/sys/class/backlight").exists() else []
        wifi_status = "unavailable (no NetworkManager/hardware)"
        if has_nm:
            proc = subprocess.run(["nmcli", "-t", "-f", "WIFI", "g"], capture_output=True, text=True, timeout=2, check=False)
            wifi_status = proc.stdout.strip() or "available"
        return {
            "wifi": {"supported": has_nm, "status": wifi_status},
            "bluetooth": {"supported": has_bt},
            "audio": {"supported": has_wp},
            "display": {"supported": has_randr},
            "cinnamon": {"supported": has_cinnamon, "gsettings": has_gsettings},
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

    @staticmethod
    def _gsettings_set(schema: str, key: str, value: str) -> None:
        if shutil.which("gsettings"):
            subprocess.run(["gsettings", "set", schema, key, value], check=False, timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    @classmethod
    def _apply_os_setting(cls, key: str, val: Any) -> str | None:
        if key == "volume":
            pct = max(0, min(100, int(val)))
            if shutil.which("wpctl"):
                subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{pct/100:.2f}"], check=False, timeout=2)
                return "applied via wpctl"
            if shutil.which("pactl"):
                subprocess.run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{pct}%"], check=False, timeout=2)
                return "applied via pactl"
            return "saved preference (no PipeWire/PulseAudio hardware sink on host)"
        if key == "brightness":
            pct = max(10, min(100, int(val)))
            if shutil.which("brightnessctl"):
                subprocess.run(["brightnessctl", "set", f"{pct}%"], check=False, timeout=2)
                return "applied via brightnessctl"
            return "saved preference (no physical backlight device on host)"
        if key == "theme" and shutil.which("gsettings"):
            theme_name = "AION-Light" if str(val) == "light" else "AION-Dark"
            icon_name = "Mint-Y-Teal" if str(val) == "light" else "Mint-Y-Dark-Teal"
            cls._gsettings_set("org.cinnamon.desktop.interface", "gtk-theme", theme_name)
            cls._gsettings_set("org.cinnamon.desktop.wm.preferences", "theme", theme_name)
            cls._gsettings_set("org.cinnamon.theme", "name", theme_name)
            cls._gsettings_set("org.cinnamon.desktop.interface", "icon-theme", icon_name)
            return f"applied Cinnamon theme {theme_name}"
        if key == "night_light" and shutil.which("gsettings"):
            cls._gsettings_set("org.cinnamon.settings-daemon.plugins.color", "night-light-enabled", "true" if val else "false")
            return f"night-light={'on' if val else 'off'}"
        return None

    def set_setting(self, params: dict[str, Any]) -> dict[str, Any]:
        key = str(params.get("key", "")).strip()
        if key not in DEFAULT_SETTINGS:
            raise ValueError(f"Unsupported or protected setting key '{key}'.")
        data = self._load()
        data[key] = params.get("value")
        self._save(data)
        hw_note = self._apply_os_setting(key, data[key])
        return {"preferences": data, "updated": key, "hardware_note": hw_note}
