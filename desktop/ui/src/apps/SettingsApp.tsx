import React, { useEffect, useState } from "react";
import { Cpu, Monitor, RefreshCw, Shield, Sliders, SunMoon, AlertTriangle, Activity } from "lucide-react";
import { api } from "../api/client";
import type { HardwareStatusResponse } from "../types/aion";

interface Props {
  theme: "dark" | "light";
  onToggleTheme: (next: "dark" | "light") => void;
}

export const SettingsApp: React.FC<Props> = ({ theme, onToggleTheme }) => {
  const [tab, setTab] = useState<"hardware" | "appearance" | "system" | "security">("hardware");
  const [hw, setHw] = useState<HardwareStatusResponse | null>(null);
  const [sysInfo, setSysInfo] = useState<Record<string, unknown> | null>(null);
  const [prefs, setPrefs] = useState<Record<string, unknown>>({});
  const [audit, setAudit] = useState<Array<{ id: number; timestamp: string; capability: string; decision: string; reason: string }>>([]);
  const [events, setEvents] = useState<Array<{ source: string; level: string; title: string; detail: string; timestamp: string }>>([]);
  const [ovMode, setOvMode] = useState("auto");
  const [ovModel, setOvModel] = useState("");

  const loadHw = () => {
    api.hardwareStatus().then((res) => {
      setHw(res);
      setOvMode(res.override.enabled ? res.override.mode : "auto");
      setOvModel(res.override.model_name || "");
    }).catch(() => {});
  };

  const loadAll = () => {
    loadHw();
    api.settings().then((s) => { setSysInfo(s.capabilities); setPrefs(s.preferences); }).catch(() => {});
    api.audit().then((a) => setAudit(a.entries)).catch(() => {});
    api.events().then((e) => setEvents(e.events)).catch(() => {});
  };

  useEffect(() => {
    loadAll();
  }, []);

  const applyOverride = async () => {
    await api.setHardwareOverride({
      enabled: ovMode !== "auto" || Boolean(ovModel),
      mode: ovMode,
      model_name: ovModel || null,
    });
    loadHw();
  };

  const testGpuFallback = async () => {
    await api.simulateGpuFailure();
    await api.simulateGpuFailure();
    loadHw();
  };

  const savePref = async (key: string, value: unknown) => {
    await api.updateSettingApproved(key, value);
    if (key === "theme" && (value === "dark" || value === "light")) {
      onToggleTheme(value);
    }
    loadAll();
  };

  return (
    <div style={{ display: "grid", gridTemplateColumns: "185px 1fr", gap: 14, height: "100%" }}>
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <button className="btn" style={{ justifyContent: "flex-start", background: tab === "hardware" ? "var(--accent-soft)" : undefined }} onClick={() => setTab("hardware")}><Cpu size={14} /> AI Hardware</button>
        <button className="btn" style={{ justifyContent: "flex-start", background: tab === "appearance" ? "var(--accent-soft)" : undefined }} onClick={() => setTab("appearance")}><SunMoon size={14} /> Appearance</button>
        <button className="btn" style={{ justifyContent: "flex-start", background: tab === "system" ? "var(--accent-soft)" : undefined }} onClick={() => setTab("system")}><Sliders size={14} /> System & Voice</button>
        <button className="btn" style={{ justifyContent: "flex-start", background: tab === "security" ? "var(--accent-soft)" : undefined }} onClick={() => setTab("security")}><Shield size={14} /> Logs & Audit</button>
      </div>

      <div style={{ display: "flex", flexDirection: "column", gap: 12, overflow: "auto" }}>
        {tab === "hardware" && hw && (
          <>
            <div className="card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                <div style={{ fontWeight: 700, fontSize: 15 }}>AI Hardware Status & Model Optimizer</div>
                <button className="btn" onClick={loadHw}><RefreshCw size={13} /> Refresh</button>
              </div>
              <div className="grid-2">
                <div>
                  <div className="muted">Selected Model</div>
                  <div className="mono" style={{ fontWeight: 700, marginTop: 2 }}>{hw.telemetry.active_plan.selected_model}</div>
                  <span className="badge" style={{ marginTop: 6 }}>{hw.telemetry.active_plan.model_tier.toUpperCase()}</span>
                </div>
                <div>
                  <div className="muted">Active Inference Device</div>
                  <div style={{ fontWeight: 700, marginTop: 2 }}>
                    {hw.telemetry.active_plan.execution_mode.toUpperCase()} ({hw.telemetry.active_plan.backend})
                  </div>
                  <span className={`badge ${hw.telemetry.active_plan.fallback_active ? "warn" : "ok"}`} style={{ marginTop: 6 }}>
                    {hw.telemetry.active_plan.fallback_active ? "CPU Fallback Active" : "Optimal Selection"}
                  </span>
                </div>
              </div>
              <div className="muted" style={{ marginTop: 10 }}>{hw.telemetry.active_plan.reason}</div>
              <div className="muted" style={{ marginTop: 6 }}>
                Model Reloads: <b>{hw.telemetry.model_reload_count}</b> | GPU Failure Streak: <b>{hw.telemetry.gpu_failure_streak}</b> |
                Throughput: <b>{hw.telemetry.last_tokens_per_sec ? `${hw.telemetry.last_tokens_per_sec} tok/s` : "Idle / Deterministic"}</b>
              </div>
            </div>

            <div className="grid-2">
              <div className="card">
                <div style={{ fontWeight: 600, marginBottom: 6 }}>CPU & System Memory</div>
                <div style={{ fontSize: 13 }}>{hw.profile.cpu.model}</div>
                <div className="muted">{hw.profile.cpu.physical_cores} cores / {hw.profile.cpu.logical_threads} threads ({hw.profile.cpu.flags.join(", ")})</div>
                <div style={{ marginTop: 8, fontSize: 12 }}>RAM: {hw.telemetry.ram_used_mb} / {hw.telemetry.ram_total_mb} MB ({hw.telemetry.ram_percent}%)</div>
                <div className="bar-track" style={{ marginTop: 4 }}><div className="bar-fill" style={{ width: `${hw.telemetry.ram_percent}%` }} /></div>
              </div>

              <div className="card">
                <div style={{ fontWeight: 600, marginBottom: 6 }}>Detected GPUs</div>
                {hw.profile.gpus.length === 0 ? (
                  <div className="muted">No CUDA/ROCm/Intel accelerated GPU detected on this host — running optimized CPU inference.</div>
                ) : (
                  hw.profile.gpus.map((g) => (
                    <div key={g.index} style={{ fontSize: 12, marginBottom: 6 }}>
                      <b>{g.vendor.toUpperCase()} {g.model}</b> ({g.driver})<br />
                      VRAM: {g.vram_used_mb}/{g.vram_total_mb} MB | Backends: {g.backends.join(", ")}
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="card">
              <div style={{ fontWeight: 600, marginBottom: 8 }}>Manual Inference Override (Memory-Safe)</div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                <select className="input" style={{ width: 150 }} value={ovMode} onChange={(e) => setOvMode(e.target.value)}>
                  <option value="auto">Auto Select</option>
                  <option value="gpu">Force GPU</option>
                  <option value="hybrid">Hybrid GPU+CPU</option>
                  <option value="cpu">Force CPU</option>
                </select>
                <select className="input" style={{ flex: 1, minWidth: 200 }} value={ovModel} onChange={(e) => setOvModel(e.target.value)}>
                  <option value="">Auto-Select Model by RAM/VRAM</option>
                  {hw.catalog.map((m) => (
                    <option key={m.name} value={m.name}>{m.name} ({m.tier}, {m.ram_required_mb} MB RAM)</option>
                  ))}
                </select>
                <button className="btn primary" onClick={applyOverride}>Apply</button>
                <button className="btn" onClick={testGpuFallback}><AlertTriangle size={13} /> Test Fallback</button>
              </div>
            </div>
          </>
        )}

        {tab === "appearance" && (
          <div className="card">
            <div style={{ fontWeight: 600, marginBottom: 10 }}>AION Theme & Glass Surface</div>
            <div style={{ display: "flex", gap: 10 }}>
              <button className={`btn ${theme === "dark" ? "primary" : ""}`} onClick={() => savePref("theme", "dark")}>Dark Glass</button>
              <button className={`btn ${theme === "light" ? "primary" : ""}`} onClick={() => savePref("theme", "light")}>Light Frosted</button>
            </div>
          </div>
        )}

        {tab === "system" && (
          <>
            <div className="card">
              <div style={{ fontWeight: 600, marginBottom: 10 }}>Privacy & Device Controls</div>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                <button
                  className={`btn ${prefs.mic_privacy_muted ? "danger" : "primary"}`}
                  onClick={() => savePref("mic_privacy_muted", !prefs.mic_privacy_muted)}
                >
                  Microphone: {prefs.mic_privacy_muted ? "Muted (Private)" : "Active"}
                </button>
                <button className="btn" onClick={() => savePref("volume", Number(prefs.volume ?? 70) === 0 ? 70 : 0)}>
                  Volume: {String(prefs.volume ?? 70)}%
                </button>
                <button className="btn" onClick={() => savePref("brightness", Number(prefs.brightness ?? 80) >= 80 ? 50 : 85)}>
                  Brightness: {String(prefs.brightness ?? 80)}%
                </button>
              </div>
            </div>
            <div className="card">
              <div style={{ fontWeight: 600, marginBottom: 8, display: "flex", alignItems: "center", gap: 6 }}><Monitor size={15} /> Linux Hardware Interfaces</div>
              <pre className="mono muted" style={{ fontSize: 12 }}>{JSON.stringify(sysInfo, null, 2)}</pre>
            </div>
          </>
        )}

        {tab === "security" && (
          <>
            <div className="card">
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                <div style={{ fontWeight: 600, display: "flex", alignItems: "center", gap: 6 }}><Activity size={14} /> Live PC Event Log</div>
                <button className="btn" onClick={loadAll}><RefreshCw size={12} /> Refresh</button>
              </div>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: 180, overflow: "auto" }}>
                {events.map((ev, idx) => (
                  <div key={idx} style={{ fontSize: 11, borderBottom: "1px solid var(--border-glass)", paddingBottom: 4 }}>
                    <span className={`badge ${ev.level === "error" ? "err" : ev.level === "warn" ? "warn" : "ok"}`}>{ev.source}</span>{" "}
                    <b>{ev.title}</b> — <span className="muted">{ev.detail}</span>
                  </div>
                ))}
              </div>
            </div>
            <div className="card">
              <div style={{ fontWeight: 600, marginBottom: 8 }}>Permission Broker Audit Log</div>
              <div style={{ display: "flex", flexDirection: "column", gap: 6, maxHeight: 180, overflow: "auto" }}>
                {audit.map((a) => (
                  <div key={a.id} style={{ fontSize: 11, borderBottom: "1px solid var(--border-glass)", paddingBottom: 6 }}>
                    <span className={`badge ${a.decision === "allowed" ? "ok" : a.decision === "denied" ? "err" : "warn"}`}>{a.decision}</span>{" "}
                    <b className="mono">{a.capability}</b> — <span className="muted">{a.reason}</span>
                  </div>
                ))}
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
};
