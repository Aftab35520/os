"""Application discovery, launching, history, and PackageKit-backed management."""

from __future__ import annotations

import os
import shutil
import signal
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.broker.broker import PermissionBroker


class AppManager:
    """Manages desktop applications via XDG .desktop entries and trusted package tools."""

    DESKTOP_DIRS = [
        Path("/usr/share/applications"),
        Path("/usr/local/share/applications"),
        Path.home() / ".local/share/applications",
    ]

    def __init__(self, broker: PermissionBroker, db_path: str | Path = "/opt/aion/data/aion.db") -> None:
        self.broker = broker
        self.db_path = Path(db_path)
        self._running: dict[str, int] = {}
        self._init_db()
        self._register_all()

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_launch_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    app_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    launched_at TEXT NOT NULL
                )
                """
            )

    def _register_all(self) -> None:
        b = self.broker
        b.register("app.list", self.list_apps)
        b.register("app.search", self.search_apps)
        b.register("app.details", self.app_details)
        b.register("app.launch", self.launch_app)
        b.register("app.close", self.close_app)
        b.register("app.install", self.install_package, preview=self._preview_pkg)
        b.register("app.uninstall", self.uninstall_package, preview=self._preview_pkg)

    def _scan_desktop_entries(self) -> list[dict[str, Any]]:
        apps: dict[str, dict[str, Any]] = {}
        for d in self.DESKTOP_DIRS:
            if not d.exists():
                continue
            for file in sorted(d.glob("*.desktop")):
                app_id = file.stem
                if app_id in apps:
                    continue
                entry = self._parse_desktop(file)
                if entry and not entry.get("nodisplay"):
                    apps[app_id] = entry
        builtins = [
            {"id": "aion-files", "name": "AION Files", "comment": "AI-powered file manager", "categories": ["System", "FileManager"], "exec": "aion:files", "builtin": True},
            {"id": "aion-monitor", "name": "Resource Monitor", "comment": "CPU, RAM, GPU, and process monitor", "categories": ["System", "Monitor"], "exec": "aion:monitor", "builtin": True},
            {"id": "aion-settings", "name": "AION Settings", "comment": "System & AI hardware settings", "categories": ["Settings"], "exec": "aion:settings", "builtin": True},
            {"id": "aion-ai", "name": "AION Command Center", "comment": "Natural-language OS control", "categories": ["Utility", "AI"], "exec": "aion:ai", "builtin": True},
        ]
        for b_app in builtins:
            apps[b_app["id"]] = b_app
        return sorted(apps.values(), key=lambda a: a["name"].lower())

    @staticmethod
    def _parse_desktop(path: Path) -> dict[str, Any] | None:
        try:
            lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            return None
        in_entry = False
        data: dict[str, str] = {}
        for line in lines:
            s = line.strip()
            if s.startswith("["):
                in_entry = s == "[Desktop Entry]"
                continue
            if in_entry and "=" in s and not s.startswith("#"):
                k, v = s.split("=", 1)
                data.setdefault(k.strip(), v.strip())
        if data.get("Type") != "Application" or not data.get("Name"):
            return None
        return {
            "id": path.stem,
            "name": data["Name"],
            "comment": data.get("Comment", ""),
            "categories": [c for c in data.get("Categories", "").split(";") if c],
            "exec": data.get("Exec", ""),
            "nodisplay": data.get("NoDisplay", "false").lower() == "true",
            "builtin": False,
        }

    def list_apps(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        apps = self._scan_desktop_entries()
        return {"apps": apps, "count": len(apps)}

    def search_apps(self, params: dict[str, Any]) -> dict[str, Any]:
        q = str(params.get("query", "")).strip().lower()
        apps = [
            a
            for a in self._scan_desktop_entries()
            if q in a["name"].lower() or q in a["id"].lower() or q in a.get("comment", "").lower()
        ]
        return {"query": q, "apps": apps, "count": len(apps)}

    def app_details(self, params: dict[str, Any]) -> dict[str, Any]:
        app_id = str(params.get("app_id", "")).strip()
        for a in self._scan_desktop_entries():
            if a["id"] == app_id or a["name"].lower() == app_id.lower():
                return a
        raise FileNotFoundError(f"Application '{app_id}' not found.")

    def launch_app(self, params: dict[str, Any]) -> dict[str, Any]:
        app = self.app_details({"app_id": params.get("app_id")})
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO app_launch_history (app_id, name, launched_at) VALUES (?, ?, ?)",
                (app["id"], app["name"], datetime.now(timezone.utc).isoformat()),
            )
        if app.get("builtin"):
            return {"launched": app["id"], "name": app["name"], "mode": "shell_window"}
        cmd_raw = app.get("exec", "").split()[0] if app.get("exec") else ""
        exe = shutil.which(cmd_raw)
        if not exe:
            raise FileNotFoundError(f"Executable '{cmd_raw}' not available in PATH.")
        proc = subprocess.Popen([exe], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._running[app["id"]] = proc.pid
        return {"launched": app["id"], "name": app["name"], "pid": proc.pid, "mode": "native"}

    def close_app(self, params: dict[str, Any]) -> dict[str, Any]:
        app_id = str(params.get("app_id", ""))
        pid = self._running.pop(app_id, None)
        if pid:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        return {"closed": app_id, "pid": pid}

    @staticmethod
    def _preview_pkg(params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        pkg = str(params.get("package", ""))
        return f"Modify package '{pkg}' via trusted PackageKit repository", {"package": pkg}

    @staticmethod
    def _run_pkcon(action: str, pkg: str) -> dict[str, Any]:
        pkcon = shutil.which("pkcon")
        if not pkcon:
            raise RuntimeError("PackageKit CLI (pkcon) is not installed on this host.")
        proc = subprocess.run([pkcon, action, "-y", pkg], capture_output=True, text=True, timeout=120, check=False)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or f"pkcon {action} failed")
        return {"package": pkg, "action": action, "output": proc.stdout.strip()}

    def install_package(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._run_pkcon("install", str(params["package"]))

    def uninstall_package(self, params: dict[str, Any]) -> dict[str, Any]:
        return self._run_pkcon("remove", str(params["package"]))
