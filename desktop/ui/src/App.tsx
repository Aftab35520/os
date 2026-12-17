import React, { useEffect, useState } from "react";
import {
  Activity,
  Bell,
  Cpu,
  FolderOpen,
  Lock,
  Moon,
  Search,
  Settings,
  Sparkles,
  Store,
  Sun,
  Wifi,
  Volume2,
  Layers,
} from "lucide-react";
import { api } from "./api/client";
import { CommandCenter } from "./apps/CommandCenter";
import { FileManager } from "./apps/FileManager";
import { ResourceMonitor } from "./apps/ResourceMonitor";
import { SettingsApp } from "./apps/SettingsApp";
import { WindowFrame } from "./components/WindowFrame";
import type { AppId } from "./types/aion";

interface WindowState {
  id: AppId;
  title: string;
  open: boolean;
  minimized: boolean;
  z: number;
  desktop: 1 | 2;
  pos: { x: number; y: number; w: number; h: number };
}

const INITIAL_WINDOWS: WindowState[] = [
  { id: "ai", title: "AION Command Center", open: true, minimized: false, z: 20, desktop: 1, pos: { x: 130, y: 36, w: 660, h: 490 } },
  { id: "files", title: "AION Files", open: false, minimized: false, z: 10, desktop: 1, pos: { x: 195, y: 60, w: 720, h: 470 } },
  { id: "monitor", title: "Resource Monitor", open: false, minimized: false, z: 11, desktop: 1, pos: { x: 245, y: 76, w: 680, h: 470 } },
  { id: "settings", title: "AION Settings", open: false, minimized: false, z: 12, desktop: 1, pos: { x: 175, y: 52, w: 760, h: 510 } },
];

export const App: React.FC = () => {
  const params = new URLSearchParams(window.location.search);
  const isCenterMode = params.get("mode") === "center";
  const initialTab = (params.get("tab") as AppId | null) || "ai";

  const [theme, setTheme] = useState<"dark" | "light">("dark");
  const [centerTab, setCenterTab] = useState<AppId>(initialTab);
  const [windows, setWindows] = useState<WindowState[]>(INITIAL_WINDOWS);
  const [topZ, setTopZ] = useState(25);
  const [startOpen, setStartOpen] = useState(false);
  const [quickOpen, setQuickOpen] = useState(false);
  const [locked, setLocked] = useState(false);
  const [activeDesktop, setActiveDesktop] = useState<1 | 2>(1);
  const [appQuery, setAppQuery] = useState("");
  const [apps, setApps] = useState<Array<{ id: string; name: string; comment: string }>>([]);
  const [hwBadge, setHwBadge] = useState("AI: Initializing");
  const [events, setEvents] = useState<Array<{ source: string; level: string; title: string; detail: string }>>([]);
  const [clock, setClock] = useState(() => new Date());
  const [ctxMenu, setCtxMenu] = useState<{ x: number; y: number } | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  useEffect(() => {
    const refresh = () => {
      api.health().then((h) => setHwBadge(`${h.active_model} • ${h.execution_mode.toUpperCase()}`)).catch(() => {});
      api.events().then((e) => setEvents(e.events.slice(0, 8))).catch(() => {});
    };
    const t = setInterval(() => { setClock(new Date()); refresh(); }, 5000);
    refresh();
    api.apps().then((r) => setApps(r.apps)).catch(() => {});
    api.settings().then((s) => {
      const th = s.preferences.theme;
      if (th === "dark" || th === "light") setTheme(th);
    }).catch(() => {});
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey && e.key.toLowerCase() === "k") || (e.altKey && e.code === "Space")) {
        e.preventDefault();
        if (isCenterMode) setCenterTab("ai");
        else openApp("ai");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      clearInterval(t);
      window.removeEventListener("keydown", onKey);
    };
  }, [isCenterMode]);

  const openApp = (id: AppId) => {
    setStartOpen(false);
    setQuickOpen(false);
    setCtxMenu(null);
    const nextZ = topZ + 1;
    setTopZ(nextZ);
    setWindows((prev) =>
      prev.map((w) => (w.id === id ? { ...w, open: true, minimized: false, z: nextZ, desktop: activeDesktop } : w))
    );
  };

  const focusWindow = (id: AppId) => {
    const nextZ = topZ + 1;
    setTopZ(nextZ);
    setWindows((prev) => prev.map((w) => (w.id === id ? { ...w, z: nextZ } : w)));
  };

  const iconFor = (id: AppId) => {
    if (id === "ai") return <Sparkles size={15} color="#0FB6A8" />;
    if (id === "files") return <FolderOpen size={15} color="#fbbf24" />;
    if (id === "monitor") return <Activity size={15} color="#34d399" />;
    return <Settings size={15} color="#0FB6A8" />;
  };

  if (isCenterMode) {
    return (
      <div className="aion-center-shell">
        <aside className="aion-center-rail">
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10, padding: "4px 6px 16px" }}>
              <div style={{ width: 32, height: 32, borderRadius: 10, background: "linear-gradient(135deg,#0FB6A8,#1C2935)", display: "grid", placeItems: "center", color: "#E8F0F2", fontWeight: 800 }}>
                A
              </div>
              <div>
                <div style={{ fontWeight: 700, fontSize: 14 }}>AION OS</div>
                <div className="muted" style={{ fontSize: 11 }}>Intelligence Core</div>
              </div>
            </div>
            <nav className="aion-center-nav">
              <button className={`btn ${centerTab === "ai" ? "active" : ""}`} style={{ justifyContent: "flex-start" }} onClick={() => setCenterTab("ai")}>
                <Sparkles size={15} color="#0FB6A8" /> Command Center
              </button>
              <button className={`btn ${centerTab === "files" ? "active" : ""}`} style={{ justifyContent: "flex-start" }} onClick={() => setCenterTab("files")}>
                <FolderOpen size={15} color="#fbbf24" /> Files & Storage
              </button>
              <button className={`btn ${centerTab === "monitor" ? "active" : ""}`} style={{ justifyContent: "flex-start" }} onClick={() => setCenterTab("monitor")}>
                <Activity size={15} color="#34d399" /> Resource Monitor
              </button>
              <button className={`btn ${centerTab === "settings" ? "active" : ""}`} style={{ justifyContent: "flex-start" }} onClick={() => setCenterTab("settings")}>
                <Settings size={15} color="#0FB6A8" /> AI & System Settings
              </button>
              <button className="btn" style={{ justifyContent: "flex-start", marginTop: 8 }} onClick={() => api.brokerExecute("app.launch", { app_id: "mintinstall" }).catch(() => {})}>
                <Store size={15} color="#0FB6A8" /> Software Manager
              </button>
            </nav>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div className="card" style={{ padding: 10, fontSize: 11 }}>
              <div className="muted" style={{ marginBottom: 4 }}>Inference Engine</div>
              <div className="mono" style={{ color: "var(--accent)", fontWeight: 600 }}>{hwBadge}</div>
            </div>
            <button className="btn" style={{ justifyContent: "center" }} onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}>
              {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />} {theme === "dark" ? "Light Theme" : "Dark Theme"}
            </button>
          </div>
        </aside>
        <main className="aion-center-main">
          {centerTab === "ai" && <CommandCenter />}
          {centerTab === "files" && <FileManager />}
          {centerTab === "monitor" && <ResourceMonitor />}
          {centerTab === "settings" && <SettingsApp theme={theme} onToggleTheme={setTheme} />}
        </main>
      </div>
    );
  }

  const filteredApps = apps.filter((a) => !appQuery || a.name.toLowerCase().includes(appQuery.toLowerCase()));

  if (locked) {
    return (
      <div className="aion-desktop" style={{ display: "grid", placeItems: "center" }}>
        <div className="glass card" style={{ width: 340, textAlign: "center", padding: 28 }}>
          <div style={{ fontSize: 44, fontWeight: 700, marginBottom: 4 }}>
            {clock.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          </div>
          <div className="muted" style={{ marginBottom: 20 }}>AION OS • Locked Session</div>
          <button className="btn primary" style={{ width: "100%", justifyContent: "center" }} onClick={() => setLocked(false)}>
            Unlock Workspace
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      className="aion-desktop"
      onClick={() => { setCtxMenu(null); }}
      onContextMenu={(e) => {
        e.preventDefault();
        setCtxMenu({ x: e.clientX, y: e.clientY });
      }}
    >
      <div className="desktop-icons">
        <button className="desktop-icon" onDoubleClick={() => openApp("ai")} onClick={() => openApp("ai")}>
          <Sparkles size={28} color="#0FB6A8" /><span>AION AI</span>
        </button>
        <button className="desktop-icon" onDoubleClick={() => openApp("files")} onClick={() => openApp("files")}>
          <FolderOpen size={28} color="#fbbf24" /><span>Files</span>
        </button>
        <button className="desktop-icon" onDoubleClick={() => openApp("monitor")} onClick={() => openApp("monitor")}>
          <Activity size={28} color="#34d399" /><span>Monitor</span>
        </button>
        <button className="desktop-icon" onDoubleClick={() => openApp("settings")} onClick={() => openApp("settings")}>
          <Settings size={28} color="#0FB6A8" /><span>Settings</span>
        </button>
      </div>

      {ctxMenu && (
        <div className="glass card" style={{ position: "fixed", left: ctxMenu.x, top: ctxMenu.y, zIndex: 980, width: 200, display: "flex", flexDirection: "column", gap: 4 }}>
          <button className="btn" onClick={() => openApp("ai")}><Sparkles size={14} /> Open AI Command</button>
          <button className="btn" onClick={() => openApp("files")}><FolderOpen size={14} /> Open Files</button>
          <button className="btn" onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}><Sun size={14} /> Toggle Theme</button>
          <button className="btn" onClick={() => setLocked(true)}><Lock size={14} /> Lock Screen</button>
        </div>
      )}

      {windows
        .filter((w) => w.open && w.desktop === activeDesktop)
        .map((w) => (
          <WindowFrame
            key={w.id}
            title={w.title}
            icon={iconFor(w.id)}
            zIndex={w.z}
            initialPos={w.pos}
            minimized={w.minimized}
            onFocus={() => focusWindow(w.id)}
            onMinimize={() => setWindows((prev) => prev.map((x) => (x.id === w.id ? { ...x, minimized: true } : x)))}
            onClose={() => setWindows((prev) => prev.map((x) => (x.id === w.id ? { ...x, open: false } : x)))}
          >
            {w.id === "ai" && <CommandCenter />}
            {w.id === "files" && <FileManager />}
            {w.id === "monitor" && <ResourceMonitor />}
            {w.id === "settings" && <SettingsApp theme={theme} onToggleTheme={setTheme} />}
          </WindowFrame>
        ))}

      {startOpen && (
        <div className="popover-panel glass start-menu" onClick={(e) => e.stopPropagation()}>
          <div style={{ display: "flex", gap: 8, alignItems: "center", marginBottom: 12 }}>
            <Search size={16} />
            <input className="input" value={appQuery} onChange={(e) => setAppQuery(e.target.value)} placeholder="Search AION apps and actions..." autoFocus />
          </div>
          <div className="muted" style={{ fontWeight: 600, marginBottom: 8 }}>Applications ({filteredApps.length})</div>
          <div className="grid-2" style={{ maxHeight: 280, overflow: "auto" }}>
            {filteredApps.slice(0, 16).map((a) => (
              <button
                key={a.id}
                className="btn"
                style={{ justifyContent: "flex-start" }}
                onClick={() => {
                  if (a.id === "aion-files") openApp("files");
                  else if (a.id === "aion-monitor") openApp("monitor");
                  else if (a.id === "aion-settings") openApp("settings");
                  else if (a.id === "aion-ai") openApp("ai");
                  else api.brokerExecute("app.launch", { app_id: a.id });
                  setStartOpen(false);
                }}
              >
                <Sparkles size={14} />
                <div style={{ textAlign: "left" }}>
                  <div style={{ fontSize: 12, fontWeight: 600 }}>{a.name}</div>
                  <div className="muted" style={{ fontSize: 11 }}>{a.comment || a.id}</div>
                </div>
              </button>
            ))}
          </div>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 14, paddingTop: 10, borderTop: "1px solid var(--border-glass)" }}>
            <span className="muted">AION Session (Broker Protected)</span>
            <button className="btn" onClick={() => { setStartOpen(false); setLocked(true); }}><Lock size={14} /> Lock</button>
          </div>
        </div>
      )}

      {quickOpen && (
        <div className="popover-panel glass quick-panel" onClick={(e) => e.stopPropagation()}>
          <div style={{ fontWeight: 700, fontSize: 14, marginBottom: 10 }}>Quick Settings & Activity</div>
          <div className="grid-2" style={{ marginBottom: 12 }}>
            <button className="btn" onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}>
              {theme === "dark" ? <Sun size={14} /> : <Moon size={14} />} {theme === "dark" ? "Light Mode" : "Dark Mode"}
            </button>
            <button className="btn" onClick={() => { setQuickOpen(false); openApp("settings"); }}>
              <Cpu size={14} /> AI Hardware
            </button>
          </div>
          <div className="card" style={{ fontSize: 12, marginBottom: 10 }}>
            <div style={{ fontWeight: 600, marginBottom: 4 }}>Active AI Engine</div>
            <div className="mono muted">{hwBadge}</div>
          </div>
          <div className="card" style={{ fontSize: 11, maxHeight: 190, overflow: "auto" }}>
            <div style={{ fontWeight: 600, marginBottom: 6 }}>Live PC Activity</div>
            {events.map((ev, i) => (
              <div key={i} style={{ marginBottom: 5, borderBottom: "1px solid var(--border-glass)", paddingBottom: 4 }}>
                <b>{ev.title}</b> <span className="muted">({ev.source})</span>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="taskbar glass" onClick={(e) => e.stopPropagation()}>
        <div className="taskbar-group">
          <button className="tb-btn tb-orb" onClick={() => { setStartOpen((v) => !v); setQuickOpen(false); }}>AION</button>
          <button className="tb-btn" onClick={() => openApp("ai")} title="AI Command Center (Ctrl+K)"><Sparkles size={15} /> Ask AI</button>
          <button className="tb-btn" onClick={() => setActiveDesktop((d) => (d === 1 ? 2 : 1))} title="Virtual Desktop"><Layers size={14} /> D{activeDesktop}</button>
        </div>

        <div className="taskbar-group">
          {windows.filter((w) => w.open).map((w) => (
            <button
              key={w.id}
              className={`tb-btn ${!w.minimized ? "active" : ""}`}
              onClick={() => (w.minimized ? openApp(w.id) : focusWindow(w.id))}
            >
              {iconFor(w.id)}
              <span>{w.title.replace("AION ", "")}</span>
            </button>
          ))}
        </div>

        <div className="taskbar-group">
          <button className="tb-btn" onClick={() => openApp("settings")} title="AI Hardware Status">
            <Cpu size={14} /> <span className="mono" style={{ fontSize: 11 }}>{hwBadge}</span>
          </button>
          <button className="tb-btn" onClick={() => { setQuickOpen((v) => !v); setStartOpen(false); }}>
            <Wifi size={14} /><Volume2 size={14} /><Bell size={14} />
          </button>
          <div style={{ fontSize: 12, textAlign: "right", padding: "0 6px" }}>
            <div style={{ fontWeight: 600 }}>{clock.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</div>
            <div className="muted" style={{ fontSize: 10 }}>{clock.toLocaleDateString()}</div>
          </div>
        </div>
      </div>
    </div>
  );
};
