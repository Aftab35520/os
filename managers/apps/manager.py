"""Application discovery, launching, Flatpak/APT/AppImage/Wine support, and Software Manager integration."""

from __future__ import annotations

import os
import shlex
import shutil
import signal
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from core.broker.broker import PermissionBroker


class AppManager:
    """Manages desktop applications via XDG .desktop entries, Flatpak, AppImage, APT/PackageKit, and Wine."""

    DESKTOP_DIRS = [
        Path("/usr/share/applications"),
        Path("/usr/local/share/applications"),
        Path("/var/lib/flatpak/exports/share/applications"),
        Path.home() / ".local/share/applications",
        Path.home() / ".local/share/flatpak/exports/share/applications",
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
        b.register("app.compat_check", self.check_compatibility)
        b.register("app.run_windows_exe", self.run_windows_exe, preview=self._preview_exe)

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
                    entry["source"] = "flatpak" if "flatpak" in str(d) else "system"
                    apps[app_id] = entry

        appimage_dir = Path.home() / "Applications"
        if appimage_dir.exists():
            for img in sorted(appimage_dir.glob("*.AppImage")):
                app_id = f"appimage-{img.stem}"
                apps.setdefault(
                    app_id,
                    {
                        "id": app_id,
                        "name": img.stem,
                        "comment": "Portable AppImage application",
                        "categories": ["Utility"],
                        "exec": str(img),
                        "nodisplay": False,
                        "builtin": False,
                        "source": "appimage",
                    },
                )
        return list(apps.values())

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
            "icon": data.get("Icon", ""),
            "nodisplay": data.get("NoDisplay", "false").lower() == "true",
            "builtin": False,
        }

    def list_apps(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        apps = self._scan_desktop_entries()
        return {
            "apps": apps,
            "count": len(apps),
            "ecosystems": {
                "apt_packagekit": shutil.which("pkcon") is not None or shutil.which("apt-get") is not None,
                "software_manager": shutil.which("mintinstall") is not None,
                "flatpak": shutil.which("flatpak") is not None,
                "wine": shutil.which("wine") is not None,
                "bottles": shutil.which("bottles") is not None or shutil.which("flatpak") is not None,
            },
        }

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

    @staticmethod
    def _clean_exec_argv(exec_line: str) -> list[str]:
        tokens = [t for t in shlex.split(exec_line) if not (len(t) == 2 and t.startswith("%"))]
        return tokens

    def launch_app(self, params: dict[str, Any]) -> dict[str, Any]:
        app = self.app_details({"app_id": params.get("app_id")})
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO app_launch_history (app_id, name, launched_at) VALUES (?, ?, ?)",
                (app["id"], app["name"], datetime.now(timezone.utc).isoformat()),
            )
        if app.get("builtin"):
            return {"launched": app["id"], "name": app["name"], "mode": "shell_window"}
        argv = self._clean_exec_argv(app.get("exec", ""))
        cmd_raw = argv[0] if argv else ""
        exe = cmd_raw if (cmd_raw.startswith("/") and os.access(cmd_raw, os.X_OK)) else shutil.which(cmd_raw)
        if not exe:
            raise FileNotFoundError(f"Executable '{cmd_raw}' not available in PATH.")
        argv[0] = exe
        proc = subprocess.Popen(argv, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._running[app["id"]] = proc.pid
        return {"launched": app["id"], "name": app["name"], "pid": proc.pid, "mode": app.get("source", "native")}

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
        source = str(params.get("source", "auto"))
        return f"Modify package '{pkg}' via trusted {source} repository", {"package": pkg, "source": source}

    @staticmethod
    def _run_pkcon(action: str, pkg: str) -> dict[str, Any]:
        pkcon = shutil.which("pkcon")
        if not pkcon:
            raise RuntimeError("PackageKit CLI (pkcon) is not installed on this host.")
        proc = subprocess.run([pkcon, action, "-y", pkg], capture_output=True, text=True, timeout=180, check=False)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or f"pkcon {action} failed")
        return {"package": pkg, "action": action, "backend": "packagekit", "output": proc.stdout.strip()}

    @staticmethod
    def _run_flatpak(action: str, app_ref: str) -> dict[str, Any]:
        fp = shutil.which("flatpak")
        if not fp:
            raise RuntimeError("Flatpak is not installed on this host.")
        cmd = [fp, action, "-y", "flathub", app_ref] if action == "install" else [fp, action, "-y", app_ref]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or f"flatpak {action} failed")
        return {"package": app_ref, "action": action, "backend": "flatpak", "output": proc.stdout.strip()}

    def install_package(self, params: dict[str, Any]) -> dict[str, Any]:
        pkg = str(params["package"]).strip()
        source = str(params.get("source", "auto")).lower()
        if source == "flatpak" or (source == "auto" and "." in pkg and not pkg.endswith(".deb")):
            return self._run_flatpak("install", pkg)
        return self._run_pkcon("install", pkg)

    def uninstall_package(self, params: dict[str, Any]) -> dict[str, Any]:
        pkg = str(params["package"]).strip()
        source = str(params.get("source", "auto")).lower()
        if source == "flatpak" or (source == "auto" and "." in pkg):
            return self._run_flatpak("uninstall", pkg)
        return self._run_pkcon("remove", pkg)

    @staticmethod
    def check_compatibility(params: dict[str, Any]) -> dict[str, Any]:
        target = str(params.get("target", "")).strip()
        low = target.lower()
        has_wine = shutil.which("wine") is not None
        has_kvm = Path("/dev/kvm").exists() and shutil.which("qemu-system-x86_64") is not None
        if low.endswith((".exe", ".msi")):
            status = "Windows compatible through Wine" if has_wine else "Requires Windows VM"
            recommendation = (
                "Launch with Wine (some DRM/anti-cheat or Office/Adobe installers are unsupported)."
                if has_wine
                else "Install wine or run inside a licensed KVM Windows VM."
            )
            return {
                "target": target,
                "status": status,
                "wine_available": has_wine,
                "kvm_available": has_kvm,
                "recommendation": recommendation,
            }
        if low.endswith((".deb", ".appimage", ".flatpakref")) or "/" not in target:
            return {
                "target": target,
                "status": "Native Linux",
                "wine_available": has_wine,
                "kvm_available": has_kvm,
                "recommendation": "Use Software Manager (APT/Flatpak) or native launcher.",
            }
        return {"target": target, "status": "Unsupported", "wine_available": has_wine, "kvm_available": has_kvm}

    @staticmethod
    def _preview_exe(params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        path = str(params.get("path", ""))
        return f"Run Windows executable '{path}' via Wine", {"path": path}

    def run_windows_exe(self, params: dict[str, Any]) -> dict[str, Any]:
        wine = shutil.which("wine")
        if not wine:
            raise RuntimeError("Wine is not installed on this system.")
        target = Path(os.path.realpath(str(params.get("path", "")))).expanduser()
        if not target.exists() or target.suffix.lower() not in {".exe", ".msi"}:
            raise FileNotFoundError(f"Windows installer/executable not found: {target}")
        proc = subprocess.Popen([wine, str(target)], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"launched": target.name, "path": str(target), "pid": proc.pid, "mode": "wine"}
