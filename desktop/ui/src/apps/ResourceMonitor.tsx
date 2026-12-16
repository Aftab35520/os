import React, { useEffect, useState } from "react";
import { Activity, Cpu, HardDrive, MemoryStick } from "lucide-react";
import { api } from "../api/client";

export const ResourceMonitor: React.FC = () => {
  const [data, setData] = useState<Awaited<ReturnType<typeof api.resources>> | null>(null);

  const load = () => { api.resources().then(setData).catch(() => {}); };
  useEffect(() => {
    load();
    const id = setInterval(load, 3000);
    return () => clearInterval(id);
  }, []);

  if (!data) return <div className="muted">Loading telemetry...</div>;
  const { snapshot: s, processes } = data;

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      <div className="grid-2">
        <div className="card">
          <div className="muted" style={{ display: "flex", alignItems: "center", gap: 6 }}><Cpu size={14} /> CPU Usage</div>
          <div style={{ fontSize: 24, fontWeight: 700, margin: "6px 0" }}>{s.cpu_percent.toFixed(1)}%</div>
          <div className="bar-track"><div className="bar-fill" style={{ width: `${Math.min(100, s.cpu_percent)}%` }} /></div>
        </div>
        <div className="card">
          <div className="muted" style={{ display: "flex", alignItems: "center", gap: 6 }}><MemoryStick size={14} /> Memory</div>
          <div style={{ fontSize: 24, fontWeight: 700, margin: "6px 0" }}>{s.ram_used_mb} / {s.ram_total_mb} MB</div>
          <div className="bar-track"><div className="bar-fill" style={{ width: `${s.ram_percent}%` }} /></div>
        </div>
        <div className="card">
          <div className="muted" style={{ display: "flex", alignItems: "center", gap: 6 }}><HardDrive size={14} /> Disk (/)</div>
          <div style={{ fontSize: 24, fontWeight: 700, margin: "6px 0" }}>{s.disk_used_gb} / {s.disk_total_gb} GB</div>
          <div className="bar-track"><div className="bar-fill" style={{ width: `${s.disk_percent}%` }} /></div>
        </div>
        <div className="card">
          <div className="muted" style={{ display: "flex", alignItems: "center", gap: 6 }}><Activity size={14} /> Network I/O</div>
          <div style={{ fontSize: 14, fontWeight: 600, marginTop: 8 }}>
            TX: {(s.net_bytes_sent / 1048576).toFixed(1)} MB<br />
            RX: {(s.net_bytes_recv / 1048576).toFixed(1)} MB
          </div>
        </div>
      </div>

      <div className="card">
        <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 10 }}>Top Processes by Memory</div>
        <table style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
          <thead>
            <tr className="muted" style={{ textAlign: "left", borderBottom: "1px solid var(--border-glass)" }}>
              <th style={{ padding: "6px 4px" }}>PID</th>
              <th>Name</th>
              <th>RAM (MB)</th>
              <th>CPU %</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {processes.map((p) => (
              <tr key={p.pid} style={{ borderBottom: "1px solid var(--border-glass)" }}>
                <td className="mono" style={{ padding: "6px 4px" }}>{p.pid}</td>
                <td>{p.name}</td>
                <td className="mono">{p.memory_mb}</td>
                <td className="mono">{p.cpu_percent.toFixed(1)}</td>
                <td><span className="badge">{p.status}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
