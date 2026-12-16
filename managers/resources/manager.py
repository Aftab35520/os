"""Scoped system resource monitor & safe process manager."""

from __future__ import annotations

import os
import time
from collections import deque
from typing import Any

import psutil

from core.broker.broker import PermissionBroker
from core.broker.models import SecurityPolicyError


class ResourceManager:
    """Collects bounded CPU, RAM, Disk, Network, and process stats without exposing raw /proc."""

    def __init__(self, broker: PermissionBroker) -> None:
        self.broker = broker
        self.history: deque[dict[str, Any]] = deque(maxlen=60)
        self._register_all()

    def _register_all(self) -> None:
        self.broker.register("resource.snapshot", self.snapshot)
        self.broker.register("resource.processes", self.top_processes)
        self.broker.register("resource.history", self.get_history)
        self.broker.register("proc.terminate", self.terminate_process, preview=self._preview_terminate)

    def snapshot(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        vm = psutil.virtual_memory()
        disk = psutil.disk_usage("/")
        net = psutil.net_io_counters()
        cpu_pct = float(psutil.cpu_percent(interval=None))
        battery = None
        try:
            bat = psutil.sensors_battery()
            if bat is not None:
                battery = {"percent": bat.percent, "plugged": bat.power_plugged}
        except Exception:
            battery = None

        entry = {
            "timestamp": time.time(),
            "cpu_percent": cpu_pct,
            "cpu_cores": psutil.cpu_count(logical=False) or 1,
            "cpu_threads": psutil.cpu_count(logical=True) or 1,
            "ram_total_mb": int(vm.total // (1024 * 1024)),
            "ram_used_mb": int((vm.total - vm.available) // (1024 * 1024)),
            "ram_available_mb": int(vm.available // (1024 * 1024)),
            "ram_percent": float(vm.percent),
            "disk_total_gb": round(disk.total / (1024**3), 2),
            "disk_used_gb": round(disk.used / (1024**3), 2),
            "disk_free_gb": round(disk.free / (1024**3), 2),
            "disk_percent": float(disk.percent),
            "net_bytes_sent": net.bytes_sent,
            "net_bytes_recv": net.bytes_recv,
            "battery": battery,
        }
        self.history.append(entry)
        return entry

    def top_processes(self, params: dict[str, Any]) -> dict[str, Any]:
        sort_by = params.get("sort_by", "memory")
        limit = min(25, max(1, int(params.get("limit", 10))))
        procs = []
        current_uid = os.getuid()
        for p in psutil.process_iter(["pid", "name", "memory_info", "cpu_percent", "uids", "status"]):
            try:
                info = p.info
                mem_mb = round((info["memory_info"].rss if info["memory_info"] else 0) / (1024 * 1024), 1)
                owner_uid = info["uids"].real if info.get("uids") else -1
                procs.append(
                    {
                        "pid": info["pid"],
                        "name": info["name"] or "unknown",
                        "memory_mb": mem_mb,
                        "cpu_percent": float(info.get("cpu_percent") or 0.0),
                        "status": info.get("status", "unknown"),
                        "terminable": owner_uid == current_uid and info["pid"] > 100 and info["pid"] != os.getpid(),
                    }
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        key_fn = (lambda x: -x["cpu_percent"]) if sort_by == "cpu" else (lambda x: -x["memory_mb"])
        procs.sort(key=key_fn)
        return {"processes": procs[:limit], "total_sampled": len(procs)}

    def get_history(self, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.history:
            self.snapshot()
        return {"samples": list(self.history)}

    @staticmethod
    def _preview_terminate(params: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        pid = int(params.get("pid", 0))
        proc = psutil.Process(pid)
        return f"Terminate user process '{proc.name()}' (PID {pid})", {"pid": pid, "name": proc.name()}

    def terminate_process(self, params: dict[str, Any]) -> dict[str, Any]:
        pid = int(params.get("pid", 0))
        if pid <= 100 or pid == os.getpid():
            raise SecurityPolicyError("PROTECTED_PROCESS", "Cannot terminate system or AION core process.")
        proc = psutil.Process(pid)
        if proc.uids().real != os.getuid():
            raise SecurityPolicyError("PRIVILEGE_BOUNDARY", "Cannot terminate process owned by another user.")
        name = proc.name()
        proc.terminate()
        return {"terminated_pid": pid, "name": name}
