"""Unified live PC event & activity monitor combining broker audit, journald, and resources."""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Any

from core.broker.broker import PermissionBroker
from core.hardware.monitor import HardwareMonitor
from core.screen.observer import ScreenObserver


class SystemEventMonitor:
    """Aggregates real-time OS, security broker, resource, and desktop events."""

    def __init__(
        self,
        broker: PermissionBroker,
        hardware: HardwareMonitor,
        screen: ScreenObserver,
    ) -> None:
        self.broker = broker
        self.hardware = hardware
        self.screen = screen

    @staticmethod
    def _read_journal(limit: int = 15) -> list[dict[str, Any]]:
        if not shutil.which("journalctl"):
            return []
        try:
            proc = subprocess.run(
                ["journalctl", "-n", str(limit), "--no-pager", "-o", "json", "--quiet"],
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return []
            events: list[dict[str, Any]] = []
            for line in proc.stdout.splitlines():
                if not line.strip():
                    continue
                obj = json.loads(line)
                unit = obj.get("_SYSTEMD_UNIT") or obj.get("SYSLOG_IDENTIFIER") or "kernel"
                msg = str(obj.get("MESSAGE", ""))[:180]
                if not msg:
                    continue
                prio = int(obj.get("PRIORITY", 6))
                ts_us = int(obj.get("__REALTIME_TIMESTAMP", 0) or 0)
                ts_iso = (
                    datetime.fromtimestamp(ts_us / 1_000_000, tz=timezone.utc).isoformat()
                    if ts_us
                    else datetime.now(timezone.utc).isoformat()
                )
                events.append(
                    {
                        "source": f"system:{unit}",
                        "level": "warn" if prio <= 4 else "info",
                        "title": unit,
                        "detail": msg,
                        "timestamp": ts_iso,
                    }
                )
            return list(reversed(events))
        except Exception:
            return []

    def get_events(self, limit: int = 30) -> dict[str, Any]:
        combined: list[dict[str, Any]] = []

        for entry in self.broker.audit.recent(limit=limit):
            dec = entry.get("decision", "info")
            combined.append(
                {
                    "source": "broker",
                    "level": "error" if dec == "denied" else ("warn" if dec == "pending_approval" else "ok"),
                    "title": f"{entry.get('capability')} ({dec})",
                    "detail": entry.get("reason", ""),
                    "timestamp": entry.get("timestamp", ""),
                }
            )

        snap = self.hardware.snapshot()
        if snap.ram_percent >= 85.0:
            combined.append(
                {
                    "source": "resource",
                    "level": "warn",
                    "title": "High System Memory Usage",
                    "detail": f"RAM at {snap.ram_percent:.1f}% ({snap.ram_used_mb}/{snap.ram_total_mb} MB)",
                    "timestamp": snap.timestamp,
                }
            )
        if snap.active_plan.fallback_active:
            combined.append(
                {
                    "source": "hardware",
                    "level": "warn",
                    "title": "GPU Fallback Active",
                    "detail": snap.active_plan.reason,
                    "timestamp": snap.timestamp,
                }
            )

        scr = self.screen.get_state()
        combined.append(
            {
                "source": "desktop",
                "level": "info",
                "title": f"Active Window: {scr.get('active_app')}",
                "detail": scr.get("active_window", ""),
                "timestamp": scr.get("updated_at", ""),
            }
        )

        combined.extend(self._read_journal(limit=12))
        combined.sort(key=lambda e: e.get("timestamp", ""), reverse=True)
        return {"events": combined[:limit], "count": len(combined[:limit])}
