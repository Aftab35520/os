from pathlib import Path
from core.hardware.detector import HardwareDetector
from core.hardware.models import CPUInfo, GPUInfo, HardwareOverride, HardwareProfile, MemoryInfo
from core.hardware.monitor import HardwareMonitor
from core.hardware.optimizer import ModelOptimizer


def test_nvidia_cuda_detection_and_gpu_selection(tmp_path: Path):
    def fake_cmd(cmd):
        if cmd[0] == "nvidia-smi":
            return 0, "0, NVIDIA RTX 4070, 12288, 11800, 488, 4, 41, 560.35.03"
        return 1, ""

    det = HardwareDetector(cmd_runner=fake_cmd, drm_root=tmp_path / "no_drm")
    gpus = det.detect_gpus()
    assert len(gpus) == 1
    assert gpus[0].vendor == "nvidia"
    assert "cuda" in gpus[0].backends

    profile = HardwareProfile(
        cpu=CPUInfo(model="Ryzen 7", physical_cores=8, logical_threads=16, architecture="x86_64"),
        memory=MemoryInfo(total_mb=32768, available_mb=28000, used_mb=4768, percent=14.5),
        gpus=gpus,
    )
    opt = ModelOptimizer(override_path=tmp_path / "ov.json")
    plan = opt.select_plan(profile)
    assert plan.execution_mode == "gpu"
    assert plan.backend == "cuda"
    assert plan.selected_model == "llama3.1:8b-instruct-q4_K_M"


def test_amd_sysfs_hybrid_offload(tmp_path: Path):
    card_dev = tmp_path / "drm" / "card0" / "device"
    card_dev.mkdir(parents=True)
    (card_dev / "vendor").write_text("0x1002", encoding="utf-8")
    (card_dev / "product_name").write_text("AMD Radeon RX 6600", encoding="utf-8")
    (card_dev / "mem_info_vram_total").write_text(str(4096 * 1024 * 1024), encoding="utf-8")
    (card_dev / "mem_info_vram_used").write_text(str(512 * 1024 * 1024), encoding="utf-8")
    (card_dev / "gpu_busy_percent").write_text("10", encoding="utf-8")

    det = HardwareDetector(cmd_runner=lambda _c: (1, ""), drm_root=tmp_path / "drm")
    gpus = det.detect_gpus()
    assert len(gpus) == 1
    assert gpus[0].vendor == "amd"
    assert "vulkan" in gpus[0].backends

    profile = HardwareProfile(
        cpu=CPUInfo(model="EPYC", physical_cores=8, logical_threads=16, architecture="x86_64"),
        memory=MemoryInfo(total_mb=16384, available_mb=14000, used_mb=2384, percent=14.5),
        gpus=gpus,
    )
    opt = ModelOptimizer(override_path=tmp_path / "ov.json")
    plan = opt.select_plan(profile)
    assert plan.execution_mode in ("gpu", "hybrid")


def test_arm64_cpu_detection_and_model_selection(tmp_path: Path):
    cpuinfo = tmp_path / "cpuinfo"
    cpuinfo.write_text(
        "processor\t: 0\n"
        "Features\t: fp asimd evtstrm aes pmull sha1 sha2 crc32 asimddp sve\n"
        "CPU implementer\t: 0x51\n"
        "CPU part\t: 0x805\n",
        encoding="utf-8",
    )
    dt_model = tmp_path / "dt_model"
    dt_model.write_text("Qualcomm Snapdragon X Elite ARM64\x00", encoding="utf-8")

    det = HardwareDetector(
        cmd_runner=lambda _c: (1, ""),
        drm_root=tmp_path / "no_drm",
        cpuinfo_path=cpuinfo,
        dt_model_path=dt_model,
        arch_override="aarch64",
    )
    cpu = det.detect_cpu()
    assert cpu.architecture == "aarch64"
    assert "Qualcomm" in cpu.model
    assert "asimd" in cpu.flags
    assert "sve" in cpu.flags

    profile = HardwareProfile(
        cpu=cpu,
        memory=MemoryInfo(total_mb=16384, available_mb=12000, used_mb=4384, percent=26.7),
        gpus=[],
    )
    opt = ModelOptimizer(override_path=tmp_path / "ov.json")
    plan = opt.select_plan(profile)
    assert plan.execution_mode == "cpu"
    assert plan.backend == "cpu"
    assert plan.selected_model == "llama3.1:8b-instruct-q4_K_M"

    low_mem = HardwareProfile(
        cpu=cpu,
        memory=MemoryInfo(total_mb=4096, available_mb=2200, used_mb=1896, percent=46.3),
        gpus=[],
    )
    low_plan = opt.select_plan(low_mem)
    assert low_plan.selected_model == "qwen2.5:0.5b-instruct-q4_K_M"


def test_low_ram_cpu_never_exhausts_memory(tmp_path: Path):
    profile = HardwareProfile(
        cpu=CPUInfo(model="Intel N100", physical_cores=4, logical_threads=4, architecture="x86_64"),
        memory=MemoryInfo(total_mb=4096, available_mb=2200, used_mb=1896, percent=46.3),
        gpus=[],
    )
    opt = ModelOptimizer(override_path=tmp_path / "ov.json")
    plan = opt.select_plan(profile)
    assert plan.execution_mode == "cpu"
    assert plan.estimated_ram_mb <= opt.safe_ram_budget_mb(profile)
    assert plan.selected_model == "qwen2.5:0.5b-instruct-q4_K_M"

    safe_plan = opt.select_plan(
        profile,
        override=HardwareOverride(enabled=True, mode="cpu", model_name="llama3.1:70b-instruct-q4_K_M"),
    )
    assert safe_plan.selected_model != "llama3.1:70b-instruct-q4_K_M"


def test_gpu_failure_fallback_recovery_and_no_thrashing(tmp_path: Path):
    state = {"gpu_up": True}

    def fake_cmd(cmd):
        if cmd[0] == "nvidia-smi" and state["gpu_up"]:
            return 0, "0, NVIDIA T4, 16384, 15000, 1384, 5, 45, 550.54"
        return 1, ""

    det = HardwareDetector(cmd_runner=fake_cmd, drm_root=tmp_path / "no_drm")
    opt = ModelOptimizer(override_path=tmp_path / "ov.json")
    mon = HardwareMonitor(detector=det, optimizer=opt, failure_threshold=2, recovery_checks=3)

    assert mon.active_plan.execution_mode == "gpu"
    initial_reloads = mon.model_reload_count

    mon.refresh()
    mon.refresh()
    assert mon.model_reload_count == initial_reloads

    state["gpu_up"] = False
    mon.refresh()
    assert mon.fallback_active is False
    mon.refresh()
    assert mon.fallback_active is True
    assert mon.active_plan.execution_mode == "cpu"
    assert mon.model_reload_count == initial_reloads + 1

    state["gpu_up"] = True
    mon.refresh()
    assert mon.fallback_active is True
    mon.refresh()
    assert mon.fallback_active is True
    mon.refresh()
    assert mon.fallback_active is False
    assert mon.active_plan.execution_mode == "gpu"
