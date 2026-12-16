"""Unprivileged hardware detector for x86_64 & ARM64 CPUs, RAM, GPUs, and drivers."""

from __future__ import annotations

import platform
import shutil
import subprocess
from pathlib import Path
from typing import Callable

import psutil

from core.hardware.models import AccelBackend, CPUInfo, GPUInfo, HardwareProfile, MemoryInfo

CommandFn = Callable[[list[str]], tuple[int, str]]

ARM_IMPLEMENTERS = {
    "0x41": "ARM",
    "0x42": "Broadcom",
    "0x43": "Cavium",
    "0x46": "Fujitsu",
    "0x4e": "NVIDIA",
    "0x50": "APM",
    "0x51": "Qualcomm",
    "0x53": "Samsung",
    "0x61": "Apple",
    "0xc0": "Ampere",
}


def _default_run(cmd: list[str]) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3, check=False)
        return proc.returncode, (proc.stdout or "").strip()
    except Exception:
        return 1, ""


class HardwareDetector:
    """Detects x86_64 & ARM64 CPUs, system memory, GPUs, drivers, and AI backends without root."""

    def __init__(
        self,
        cmd_runner: CommandFn | None = None,
        drm_root: str | Path = "/sys/class/drm",
        cpuinfo_path: str | Path = "/proc/cpuinfo",
        dt_model_path: str | Path = "/proc/device-tree/model",
        arch_override: str | None = None,
    ) -> None:
        self._run = cmd_runner or _default_run
        self._drm_root = Path(drm_root)
        self._cpuinfo_path = Path(cpuinfo_path)
        self._dt_model_path = Path(dt_model_path)
        self._arch_override = arch_override

    def detect_cpu(self) -> CPUInfo:
        arch = self._arch_override or platform.machine() or "x86_64"
        model = platform.processor() or ""
        flags: list[str] = []
        arm_impl = ""
        arm_part = ""

        if self._cpuinfo_path.exists():
            try:
                text = self._cpuinfo_path.read_text(encoding="utf-8", errors="ignore")
                for line in text.splitlines():
                    if ":" not in line:
                        continue
                    k, v = (p.strip() for p in line.split(":", 1))
                    kl = k.lower()
                    if kl in ("model name", "model", "hardware") and not model:
                        model = v
                    elif kl == "cpu implementer" and not arm_impl:
                        arm_impl = ARM_IMPLEMENTERS.get(v.lower(), v)
                    elif kl == "cpu part" and not arm_part:
                        arm_part = v
                    elif kl in ("flags", "features") and not flags:
                        all_flags = set(v.split())
                        wanted = ("avx", "avx2", "avx512f", "fma", "asimd", "neon", "sve", "sve2", "asimddp", "i8mm", "bf16", "fphp")
                        flags = sorted(f for f in wanted if f in all_flags)
            except OSError:
                pass

        if (not model or model in ("x86_64", "aarch64", "arm64")) and self._dt_model_path.exists():
            try:
                model = self._dt_model_path.read_text(encoding="utf-8", errors="ignore").rstrip("\x00").strip()
            except OSError:
                pass

        if not model or model in ("x86_64", "aarch64", "arm64"):
            rc, out = self._run(["lscpu"])
            if rc == 0:
                for line in out.splitlines():
                    if line.lower().startswith("model name:"):
                        cand = line.split(":", 1)[1].strip()
                        if cand and cand != "-":
                            model = cand
                            break

        if not model or model in ("x86_64", "aarch64", "arm64"):
            if arm_impl:
                model = f"{arm_impl} ARM64 Processor ({arm_part or arch})"
            else:
                model = f"Generic {arch} Processor"

        physical = psutil.cpu_count(logical=False) or 1
        logical = psutil.cpu_count(logical=True) or physical
        return CPUInfo(
            model=model,
            physical_cores=physical,
            logical_threads=logical,
            architecture=arch,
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
            for p in (
                "/usr/lib/x86_64-linux-gnu/libze_loader.so.1",
                "/usr/lib/aarch64-linux-gnu/libze_loader.so.1",
                "/usr/lib/libze_loader.so.1",
            )
        )

        for card_dir in sorted(self._drm_root.glob("card[0-9]*")):
            dev_dir = card_dir / "device"
            vendor_file = dev_dir / "vendor"
            driver_link = dev_dir / "driver"
            driver_name = driver_link.resolve().name if driver_link.exists() else ""
            vendor_hex = ""
            if vendor_file.exists():
                try:
                    vendor_hex = vendor_file.read_text(encoding="utf-8").strip().lower()
                except OSError:
                    pass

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
                driver = "xe" if driver_name == "xe" else "i915"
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
            elif driver_name in ("msm", "panfrost", "panthor", "adreno"):
                # ARM64 integrated GPU (Qualcomm Adreno / ARM Mali) uses unified RAM; classify cleanly
                gpus.append(
                    GPUInfo(
                        index=len(gpus),
                        vendor="none",
                        model=f"ARM SoC GPU ({driver_name})",
                        vram_total_mb=0,
                        vram_free_mb=0,
                        vram_used_mb=0,
                        driver=driver_name,
                        backends=["vulkan"],
                        healthy=False,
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
