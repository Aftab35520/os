import React, { useEffect, useRef, useState } from "react";
import { Check, Eye, Mic, MicOff, RotateCcw, Send, ShieldAlert, Sparkles, Square, X } from "lucide-react";
import { api } from "../api/client";
import type { ApprovalTicket, CapabilityResult } from "../types/aion";

interface ChatItem {
  id: string;
  role: "user" | "assistant";
  text: string;
  ticket?: ApprovalTicket | null;
  origCommand?: string;
  rollbackId?: string | null;
  status?: string;
}

const SUGGESTIONS = [
  "Why is my computer slow?",
  "What buttons are on my screen?",
  "Organize my Downloads folder by file type",
  "Switch to light mode",
  "Read /boot/grub/grub.cfg (security test)",
];

export const CommandCenter: React.FC = () => {
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [handsFree, setHandsFree] = useState(false);
  const [screenLabel, setScreenLabel] = useState("AION Desktop Shell (AT-SPI2)");
  const recRef = useRef<{ stop: () => void } | null>(null);
  const [items, setItems] = useState<ChatItem[]>([
    {
      id: "welcome",
      role: "assistant",
      text: "AION Voice & AI Control ready. Say 'Hey AION...' or type any command. Normal actions run immediately with rollback; only high-risk tasks ask confirmation.",
    },
  ]);

  useEffect(() => {
    const syncScreen = () => {
      api.screen().then((s) => {
        setScreenLabel(`${s.active_app} • ${s.atspi_available ? "AT-SPI2 Live" : "No-Screenshot UI Tree"}`);
      }).catch(() => {});
    };
    syncScreen();
    const id = setInterval(syncScreen, 5000);
    return () => clearInterval(id);
  }, []);

  const speakIfHandsFree = (text: string) => {
    if (!handsFree || !("speechSynthesis" in window)) return;
    try {
      window.speechSynthesis.cancel();
      window.speechSynthesis.speak(new SpeechSynthesisUtterance(text.slice(0, 220)));
    } catch {}
  };

  const submit = async (text: string) => {
    const q = text.trim();
    if (!q || busy) return;
    setInput("");
    setBusy(true);
    const botId = `a-${Date.now()}`;
    setItems((prev) => [...prev, { id: `u-${Date.now()}`, role: "user", text: q }, { id: botId, role: "assistant", text: "..." }]);
    try {
      const resp = await fetch("/api/ai/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ input: q }),
      });
      if (!resp.body) throw new Error("Stream unavailable");
      const reader = resp.body.getReader();
      const dec = new TextDecoder();
      let acc = "";
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const lines = buf.split("\n\n");
        buf = lines.pop() || "";
        for (const chunk of lines) {
          if (!chunk.startsWith("data: ")) continue;
          const ev = JSON.parse(chunk.slice(6)) as {
            type: string;
            delta?: string;
            payload?: { reply: string; status: string; result?: CapabilityResult };
          };
          if (ev.type === "token" && ev.delta) {
            acc += ev.delta;
            setItems((prev) => prev.map((it) => (it.id === botId ? { ...it, text: acc } : it)));
          } else if (ev.type === "meta" && ev.payload) {
            const p = ev.payload;
            setItems((prev) =>
              prev.map((it) =>
                it.id === botId
                  ? {
                      ...it,
                      text: p.reply,
                      ticket: p.result?.approval_ticket ?? null,
                      origCommand: q,
                      rollbackId: p.result?.rollback_id ?? null,
                      status: p.status,
                    }
                  : it
              )
            );
            speakIfHandsFree(p.reply);
          }
        }
      }
      if (acc) speakIfHandsFree(acc);
    } catch (err) {
      setItems((prev) => prev.map((it) => (it.id === botId ? { ...it, text: String(err), status: "error" } : it)));
    } finally {
      setBusy(false);
    }
  };

  const handleApproval = async (item: ChatItem, approved: boolean) => {
    if (!item.ticket) return;
    await api.decideApproval(item.ticket.token_id, approved);
    if (!approved) {
      setItems((prev) => [...prev, { id: `rej-${Date.now()}`, role: "assistant", text: `Cancelled: ${item.ticket?.summary}` }]);
      return;
    }
    if (item.origCommand) {
      const res = await api.sendCommand(item.origCommand, item.ticket.token_id);
      setItems((prev) => [
        ...prev,
        {
          id: `done-${Date.now()}`,
          role: "assistant",
          text: res.reply,
          rollbackId: res.result?.rollback_id ?? null,
          status: res.status,
        },
      ]);
    }
  };

  const handleRollback = async (rbId: string) => {
    const res = await api.rollback(rbId);
    setItems((prev) => [...prev, { id: `rb-${Date.now()}`, role: "assistant", text: `Rollback completed (${JSON.stringify(res.data)}).` }]);
  };

  const toggleVoice = () => {
    if (handsFree) {
      setHandsFree(false);
      recRef.current?.stop();
      recRef.current = null;
      return;
    }
    const SR = (window as unknown as {
      webkitSpeechRecognition?: new () => {
        lang: string;
        continuous: boolean;
        onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
        start: () => void;
        stop: () => void;
      };
    }).webkitSpeechRecognition;
    if (!SR) {
      setItems((prev) => [...prev, { id: `v-${Date.now()}`, role: "assistant", text: "Browser SpeechRecognition unavailable here; Whisper STT (/api/voice/command) handles WAV audio input." }]);
      return;
    }
    const rec = new SR();
    rec.lang = "en-IN";
    rec.continuous = true;
    rec.onresult = (e) => {
      const last = e.results[e.results.length - 1];
      const transcript = last?.[0]?.transcript;
      if (transcript) submit(transcript);
    };
    rec.start();
    recRef.current = rec;
    setHandsFree(true);
  };

  const stopVoice = async () => {
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    await fetch("/api/voice/interrupt", { method: "POST" }).catch(() => {});
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", gap: 12 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
        <span className="badge"><Sparkles size={12} /> Risk-Aware AI Control</span>
        <span className="badge ok"><Eye size={12} /> {screenLabel}</span>
      </div>

      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        {SUGGESTIONS.map((s) => (
          <button key={s} className="btn" style={{ fontSize: 11, padding: "5px 10px" }} onClick={() => submit(s)}>
            {s}
          </button>
        ))}
      </div>

      <div style={{ flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", gap: 10, paddingRight: 4 }}>
        {items.map((m) => (
          <div
            key={m.id}
            className="card"
            style={{
              alignSelf: m.role === "user" ? "flex-end" : "flex-start",
              maxWidth: "88%",
              background: m.role === "user" ? "var(--accent-soft)" : "var(--surface-card)",
            }}
          >
            <div style={{ fontSize: 13, lineHeight: 1.5, whiteSpace: "pre-wrap" }}>{m.text}</div>
            {m.status === "denied" && (
              <div style={{ marginTop: 6 }}><span className="badge err"><ShieldAlert size={12} /> Denied by Policy</span></div>
            )}
            {m.ticket && m.ticket.status === "pending" && (
              <div className="card" style={{ marginTop: 10, background: "var(--surface-elevated)" }}>
                <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 6 }}>High-Risk Confirmation: {m.ticket.summary}</div>
                <pre className="mono muted" style={{ fontSize: 11, maxHeight: 90, overflow: "auto", marginBottom: 8 }}>
                  {JSON.stringify(m.ticket.preview, null, 2)}
                </pre>
                <div style={{ display: "flex", gap: 8 }}>
                  <button className="btn primary" onClick={() => handleApproval(m, true)}><Check size={14} /> Approve</button>
                  <button className="btn danger" onClick={() => handleApproval(m, false)}><X size={14} /> Reject</button>
                </div>
              </div>
            )}
            {m.rollbackId && (
              <div style={{ marginTop: 8 }}>
                <button className="btn" onClick={() => handleRollback(m.rollbackId!)}>
                  <RotateCcw size={13} /> Undo Action ({m.rollbackId})
                </button>
              </div>
            )}
          </div>
        ))}
      </div>

      <form onSubmit={(e) => { e.preventDefault(); submit(input); }} style={{ display: "flex", gap: 8 }}>
        <input
          className="input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Say 'Hey AION...' or type any command..."
        />
        <button type="button" className={`btn ${handsFree ? "primary" : ""}`} onClick={toggleVoice} title="Hands-Free Voice Control">
          {handsFree ? <Mic size={16} /> : <MicOff size={16} />}
        </button>
        <button type="button" className="btn" onClick={stopVoice} title="Interrupt Speech"><Square size={14} /></button>
        <button type="submit" className="btn primary" disabled={busy}><Send size={16} /></button>
      </form>
    </div>
  );
};
