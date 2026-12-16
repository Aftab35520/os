"""Unprivileged hardware detector for CPU, RAM, NVIDIA/AMD/Intel GPUs, and drivers."""

from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path
from typing import Callable

import psutil

from core.hardware.models import AccelBackend, CPUInfo, GPUInfo, HardwareProfile, MemoryInfo

CommandFn = Callable[[list[str]], tuple[int, str]]


def _default_run(cmd: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3, check=False)
        return proc.returncode, (proc.stdout or "").strip()
    except Exception:
        return 1, ""


class HardwareDetector:
    """Detects CPU, system memory, GPUs, drivers, and supported AI backends without root."""

    def __init__(
        self,
        cmd_runner: CommandFn | None = None,
        drm_root: str | Path = "/sys/class/drm",
        cpuinfo_path: str | Path = "/proc/cpuinfo",
    ) -> None:
        self._run = cmd_runner or _default_run
        self._drm_root = Path(drm_root)
        self._cpuinfo_path = Path(cpuinfo_path)

    def detect_cpu(self) -> CPUInfo:
        model = platform.processor() or "Unknown CPU"
        flags: list[str] = []
        if self._cpuinfo_path.exists():
            try:
                text = self._cpuinfo_path.read_text(encoding="utf-8", errors="ignore")
                for line in text.splitlines():
                    if line.startswith("model name") and ":" in line:
                        model = line.split(":", 1)[1].strip()
                    elif line.startswith("flags") and ":" in line:
                        all_flags = set(line.split(":", 1)[1].strip().split())
                        flags = sorted(f for f in ("avx", "avx2", "avx512f", "fma") if f in all_flags)
                        break
            except OSError:
                pass
        if model in ("", "x86_64", "Unknown CPU"):
            rc, out = self._run(["lscpu"])
            if rc == 0:
                for line in out.splitlines():
                    if line.lower().startswith("model name:"):
                        model = line.split(":", 1)[1].strip()
                        break

        physical = psutil.cpu_count(logical=False) or 1
        logical = psutil.cpu_count(logical=True) or physical
        return CPUInfo(
            model=model,
            physical_cores=physical,
            logical_threads=logical,
            architecture=platform.machine() or "x86_64",
            flags=flags,
        )

    def detect_memory(self) -> MemoryInfo:
        vm = psutil.virtual_memory()
        total_mb = int(vm.total // (1024 * 1024))
        avail_mb = int(vm.available // (1024 * 1024))
        used_mb = max(0, total_mb - avail_mb)
        return MemoryInfo(total_mb=total_mb, available_mb=avail_mb, used_mb=used_mb, percent=float(vm.percent))

    def _detect_nvidia(self) -> list[GPUInfo]:
        rc, out = self._run(
            [
                "nvidia-smi",
                "--query-gpu=index,name,memory.total,memory.free,memory.used,utilization.gpu,temperature.gpu,driver_version",
                "--format=csv,noheader,nounits",
            ]
        )
        if rc != 0 or not out:
            return []
        gpus: list[GPUInfo] = []
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 8:
                continue
            try:
                idx = int(parts[0])
                total = int(float(parts[2]))
                free = int(float(parts[3]))
                used = int(float(parts[4]))
                util = float(parts[5]) if parts[5] not in ("N/A", "[N/A]", "") else 0.0
                temp = float(parts[6]) if parts[6] not in ("N/A", "[N/A]", "") else None
                driver = parts[7]
                gpus.append(
                    GPUInfo(
                        index=idx,
                        vendor="nvidia",
                        model=parts[1],
                        vram_total_mb=total,
                        vram_free_mb=free,
                        vram_used_mb=used,
                        utilization_pct=util,
                        temperature_c=temp,
                        driver=f"nvidia-{driver}",
                        backends=["cuda", "vulkan"],
                        healthy=total > 0,
                    )
                )
            except ValueError:
                continue
        return gpus

    def _detect_drm_sysfs(self) -> list[GPUInfo]:
        if not self._drm_root.exists():
            return []
        gpus: list[GPUInfo] = []
        has_kfd = Path("/dev/kfd").exists()
        has_rocm_smi = shutil.which("rocm-smi") is not None
        has_ze = any(
            Path(p).exists()
            for p in ("/usr/lib/x86_64-linux-gnu/libze_loader.so.1", "/usr/lib/libze_loader.so.1")
        )

        for card_dir in sorted(self._drm_root.glob("card[0-9]*")):
            dev_dir = card_dir / "device"
            vendor_file = dev_dir / "vendor"
            if not vendor_file.exists():
                continue
            try:
                vendor_hex = vendor_file.read_text(encoding="utf-8").strip().lower()
            except OSError:
                continue

            if vendor_hex == "0x1002":
                vram_total = self._read_int(dev_dir / "mem_info_vram_total") // (1024 * 1024)
                vram_used = self._read_int(dev_dir / "mem_info_vram_used") // (1024 * 1024)
                vram_free = max(0, vram_total - vram_used)
                util = float(self._read_int(dev_dir / "gpu_busy_percent"))
                backends: list[AccelBackend] = []
                if has_kfd or has_rocm_smi:
                    backends.append("rocm")
                backends.append("vulkan")
                gpus.append(
                    GPUInfo(
                        index=len(gpus),
                        vendor="amd",
                        model=self._read_str(dev_dir / "product_name") or "AMD Radeon GPU",
                        vram_total_mb=vram_total,
                        vram_free_mb=vram_free,
                        vram_used_mb=vram_used,
                        utilization_pct=util,
                        driver="amdgpu",
                        backends=backends,
                        healthy=bool(backends) and (vram_total > 0 or has_kfd),
                    )
                )
            elif vendor_hex == "0x8086":
                vram_total = self._read_int(dev_dir / "lmem_total_bytes") // (1024 * 1024)
                backends = ["intel-sycl", "vulkan"] if has_ze else ["vulkan"]
                driver = "xe" if (dev_dir / "driver").resolve().name == "xe" else "i915"
                gpus.append(
                    GPUInfo(
                        index=len(gpus),
                        vendor="intel",
                        model=self._read_str(dev_dir / "label") or "Intel Graphics",
                        vram_total_mb=vram_total,
                        vram_free_mb=vram_total,
                        vram_used_mb=0,
                        driver=driver,
                        backends=backends,
                        healthy=has_ze or vram_total >= 2048,
                    )
                )
        return gpus

    @staticmethod
    def _read_int(path: Path) -> int:
        try:
            return int(path.read_text(encoding="utf-8").strip())
        except Exception:
            return 0

    @staticmethod
    def _read_str(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8").strip()
        except Exception:
            return ""

    def detect_gpus(self) -> list[GPUInfo]:
        combined = self._detect_nvidia() + self._detect_drm_sysfs()
        for i, gpu in enumerate(combined):
            gpu.index = i
        return combined

    def detect_all(self) -> HardwareProfile:
        return HardwareProfile(
            cpu=self.detect_cpu(),
            memory=self.detect_memory(),
            gpus=self.detect_gpus(),
        )
