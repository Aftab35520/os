import React, { useRef, useState } from "react";
import { Maximize2, Minimize2, Minus, X } from "lucide-react";

interface Props {
  title: string;
  icon: React.ReactNode;
  zIndex: number;
  initialPos: { x: number; y: number; w: number; h: number };
  minimized: boolean;
  onFocus: () => void;
  onMinimize: () => void;
  onClose: () => void;
  children: React.ReactNode;
}

export const WindowFrame: React.FC<Props> = ({
  title,
  icon,
  zIndex,
  initialPos,
  minimized,
  onFocus,
  onMinimize,
  onClose,
  children,
}) => {
  const [pos, setPos] = useState({ x: initialPos.x, y: initialPos.y });
  const [maximized, setMaximized] = useState(false);
  const dragRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(null);

  if (minimized) return null;

  const onMouseDown = (e: React.MouseEvent) => {
    onFocus();
    if (maximized) return;
    dragRef.current = { startX: e.clientX, startY: e.clientY, origX: pos.x, origY: pos.y };
    const onMove = (ev: MouseEvent) => {
      if (!dragRef.current) return;
      setPos({
        x: Math.max(8, dragRef.current.origX + (ev.clientX - dragRef.current.startX)),
        y: Math.max(8, dragRef.current.origY + (ev.clientY - dragRef.current.startY)),
      });
    };
    const onUp = () => {
      dragRef.current = null;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  return (
    <div
      className={`aion-window glass ${maximized ? "maximized" : ""}`}
      style={{ top: pos.y, left: pos.x, width: initialPos.w, height: initialPos.h, zIndex }}
      onMouseDown={onFocus}
    >
      <div className="window-titlebar" onMouseDown={onMouseDown}>
        <div className="window-title">
          {icon}
          <span>{title}</span>
        </div>
        <div className="window-controls" onMouseDown={(e) => e.stopPropagation()}>
          <button className="win-btn" onClick={onMinimize} title="Minimize"><Minus size={14} /></button>
          <button className="win-btn" onClick={() => setMaximized((v) => !v)} title="Maximize">
            {maximized ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
          </button>
          <button className="win-btn close" onClick={onClose} title="Close"><X size={14} /></button>
        </div>
      </div>
      <div className="window-body">{children}</div>
    </div>
  );
};
