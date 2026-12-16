"""Runtime hardware telemetry, GPU failure fallback, and hysteresis-based recovery."""

from __future__ import annotations

import psutil

from core.hardware.detector import HardwareDetector
from core.hardware.models import HardwareOverride, HardwareProfile, InferencePlan, RuntimeTelemetry
from core.hardware.optimizer import ModelOptimizer


class HardwareMonitor:
    """Monitors hardware state, avoids reload thrashing, and handles GPU fallback/recovery."""

    def __init__(
        self,
        detector: HardwareDetector | None = None,
        optimizer: ModelOptimizer | None = None,
        failure_threshold: int = 2,
        recovery_checks: int = 3,
    ) -> None:
        self.detector = detector or HardwareDetector()
        self.optimizer = optimizer or ModelOptimizer()
        self.failure_threshold = failure_threshold
        self.recovery_checks = recovery_checks

        self.profile: HardwareProfile = self.detector.detect_all()
        self.fallback_active: bool = False
        self.gpu_failure_streak: int = 0
        self.gpu_recovery_streak: int = 0
        self.model_reload_count: int = 0
        self.last_tokens_per_sec: float | None = None
        self.active_plan: InferencePlan = self.optimizer.select_plan(self.profile)

    def _apply_plan(self, new_plan: InferencePlan) -> bool:
        changed = (
            new_plan.selected_model != self.active_plan.selected_model
            or new_plan.execution_mode != self.active_plan.execution_mode
            or new_plan.backend != self.active_plan.backend
            or new_plan.gpu_index != self.active_plan.gpu_index
        )
        if changed:
            self.model_reload_count += 1
        self.active_plan = new_plan
        return changed

    def refresh(self) -> RuntimeTelemetry:
        self.profile = self.detector.detect_all()
        has_healthy_gpu = any(g.healthy and g.vendor != "none" for g in self.profile.gpus)

        if self.fallback_active:
            if has_healthy_gpu:
                self.gpu_recovery_streak += 1
                if self.gpu_recovery_streak >= self.recovery_checks:
                    self.fallback_active = False
                    self.gpu_failure_streak = 0
                    self.gpu_recovery_streak = 0
                    self._apply_plan(self.optimizer.select_plan(self.profile, force_cpu_fallback=False))
            else:
                self.gpu_recovery_streak = 0
        else:
            if self.active_plan.execution_mode in ("gpu", "hybrid") and not has_healthy_gpu:
                self.report_gpu_failure("GPU health check failed during runtime monitoring.")

        return self.snapshot()

    def report_gpu_failure(self, reason: str = "GPU execution error") -> InferencePlan:
        self.gpu_failure_streak += 1
        self.gpu_recovery_streak = 0
        if self.gpu_failure_streak >= self.failure_threshold:
            self.fallback_active = True
            plan = self.optimizer.select_plan(self.profile, force_cpu_fallback=True)
            plan.reason = f"{reason} Falling back to CPU inference."
            self._apply_plan(plan)
        return self.active_plan

    def set_override(self, override: HardwareOverride) -> InferencePlan:
        self.optimizer.save_override(override)
        self.profile = self.detector.detect_all()
        plan = self.optimizer.select_plan(
            self.profile,
            force_cpu_fallback=self.fallback_active,
            override=override,
        )
        self._apply_plan(plan)
        return self.active_plan

    def record_throughput(self, tokens_per_sec: float) -> None:
        self.last_tokens_per_sec = round(tokens_per_sec, 2)

    def snapshot(self) -> RuntimeTelemetry:
        mem = self.profile.memory
        return RuntimeTelemetry(
            cpu_percent=float(psutil.cpu_percent(interval=None)),
            ram_used_mb=mem.used_mb,
            ram_total_mb=mem.total_mb,
            ram_available_mb=mem.available_mb,
            ram_percent=mem.percent,
            gpus=self.profile.gpus,
            active_plan=self.active_plan,
            gpu_failure_streak=self.gpu_failure_streak,
            gpu_recovery_streak=self.gpu_recovery_streak,
            model_reload_count=self.model_reload_count,
            last_tokens_per_sec=self.last_tokens_per_sec,
        )
