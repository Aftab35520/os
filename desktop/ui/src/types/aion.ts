export interface ApprovalTicket {
  token_id: string;
  capability: string;
  summary: string;
  preview: Record<string, unknown>;
  expires_at: string;
  status: string;
}

export interface CapabilityResult {
  request_id: string;
  status: "ok" | "denied" | "approval_required" | "error";
  capability: string;
  data: Record<string, unknown>;
  message: string;
  approval_ticket?: ApprovalTicket | null;
  rollback_id?: string | null;
}

export interface GPUInfo {
  index: number;
  vendor: string;
  model: string;
  vram_total_mb: number;
  vram_free_mb: number;
  vram_used_mb: number;
  utilization_pct: number;
  temperature_c?: number | null;
  driver: string;
  backends: string[];
  healthy: boolean;
}

export interface InferencePlan {
  selected_model: string;
  model_tier: string;
  execution_mode: "gpu" | "hybrid" | "cpu";
  backend: string;
  gpu_index?: number | null;
  gpu_model?: string | null;
  gpu_layers_pct: number;
  cpu_threads: number;
  estimated_vram_mb: number;
  estimated_ram_mb: number;
  reason: string;
  manual_override: boolean;
  fallback_active: boolean;
}

export interface HardwareStatusResponse {
  profile: {
    cpu: { model: string; physical_cores: number; logical_threads: number; architecture: string; flags: string[] };
    memory: { total_mb: number; available_mb: number; used_mb: number; percent: number };
    gpus: GPUInfo[];
  };
  telemetry: {
    cpu_percent: number;
    ram_used_mb: number;
    ram_total_mb: number;
    ram_available_mb: number;
    ram_percent: number;
    gpus: GPUInfo[];
    active_plan: InferencePlan;
    gpu_failure_streak: number;
    gpu_recovery_streak: number;
    model_reload_count: number;
    last_tokens_per_sec?: number | null;
  };
  override: { enabled: boolean; mode: "auto" | "gpu" | "hybrid" | "cpu"; model_name?: string | null };
  catalog: Array<{ name: string; params_b: number; tier: string; vram_required_mb: number; ram_required_mb: number }>;
}

export type AppId = "ai" | "files" | "monitor" | "settings";
