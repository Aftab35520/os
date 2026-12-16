import type { CapabilityResult, HardwareStatusResponse } from "../types/aion";

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const msg = await res.text();
    throw new Error(msg || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => req<{ status: string; ollama_connected: boolean; active_model: string; execution_mode: string; backend: string }>("/api/health"),
  sendCommand: (input: string, approval_token?: string) =>
    req<{ intent: string; reply: string; status: string; result?: CapabilityResult; task?: unknown; data?: unknown }>("/api/ai/command", {
      method: "POST",
      body: JSON.stringify({ input, approval_token }),
    }),
  brokerExecute: (capability: string, params: Record<string, unknown> = {}, approval_token?: string) =>
    req<CapabilityResult>("/api/broker/execute", {
      method: "POST",
      body: JSON.stringify({ capability, params, caller_id: "aion-ui", approval_token }),
    }),
  decideApproval: (token_id: string, approved: boolean) =>
    req<{ ticket: unknown }>(`/api/approvals/${token_id}/decide`, {
      method: "POST",
      body: JSON.stringify({ approved }),
    }),
  rollback: (rollback_id: string) => req<CapabilityResult>(`/api/rollback/${rollback_id}`, { method: "POST" }),
  hardwareStatus: () => req<HardwareStatusResponse>("/api/hardware/status"),
  setHardwareOverride: (override: { enabled: boolean; mode: string; model_name?: string | null }) =>
    req<{ active_plan: unknown }>("/api/hardware/override", { method: "POST", body: JSON.stringify(override) }),
  simulateGpuFailure: () => req<{ active_plan: unknown; fallback_active: boolean }>("/api/hardware/simulate-gpu-failure", { method: "POST", body: JSON.stringify({}) }),
  listFiles: (path?: string, sortBy = "name") =>
    req<{ path: string; roots: string[]; items: Array<{ name: string; path: string; is_dir: boolean; size_bytes: number; modified: number; category: string }> }>(
      `/api/files?${new URLSearchParams({ ...(path ? { path } : {}), sort_by: sortBy })}`
    ),
  resources: () =>
    req<{
      snapshot: { cpu_percent: number; ram_used_mb: number; ram_total_mb: number; ram_percent: number; disk_used_gb: number; disk_total_gb: number; disk_percent: number; net_bytes_sent: number; net_bytes_recv: number };
      processes: Array<{ pid: number; name: string; memory_mb: number; cpu_percent: number; status: string; terminable: boolean }>;
      history: Array<{ cpu_percent: number; ram_percent: number }>;
    }>("/api/resources"),
  apps: (query?: string) =>
    req<{ apps: Array<{ id: string; name: string; comment: string; categories: string[]; builtin: boolean }> }>(
      `/api/apps${query ? `?query=${encodeURIComponent(query)}` : ""}`
    ),
  settings: () => req<{ preferences: Record<string, unknown>; capabilities: Record<string, unknown> }>("/api/settings"),
  updateSettingApproved: async (key: string, value: unknown) => {
    const first = await req<CapabilityResult>("/api/settings", {
      method: "POST",
      body: JSON.stringify({ key, value }),
    });
    if (first.status === "approval_required" && first.approval_ticket) {
      await req(`/api/approvals/${first.approval_ticket.token_id}/decide`, {
        method: "POST",
        body: JSON.stringify({ approved: true }),
      });
      return req<CapabilityResult>("/api/settings", {
        method: "POST",
        body: JSON.stringify({ key, value, approval_token: first.approval_ticket.token_id }),
      });
    }
    return first;
  },
  screen: () => req<{ active_app: string; active_window: string; atspi_available: boolean; visible_text_summary: string }>("/api/screen"),
  audit: () => req<{ entries: Array<{ id: number; timestamp: string; capability: string; decision: string; reason: string }> }>("/api/audit?limit=40"),
  events: () => req<{ events: Array<{ source: string; level: string; title: string; detail: string; timestamp: string }>; count: number }>("/api/events?limit=35"),
};
