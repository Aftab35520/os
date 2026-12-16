#!/usr/bin/env bash
set -euo pipefail

export AION_HOME="${AION_HOME:-/opt/aion}"
export OLLAMA_MODELS="${OLLAMA_MODELS:-/opt/aion/data/ollama-models}"
export NO_AT_BRIDGE=0
export GTK_MODULES=gail:atk-bridge

if [ -z "${XDG_RUNTIME_DIR:-}" ]; then
  export XDG_RUNTIME_DIR="/run/user/$(id -u)"
  if [ ! -d "$XDG_RUNTIME_DIR" ]; then
    export XDG_RUNTIME_DIR="/tmp/aion-xdg-$(id -u)"
    mkdir -p "$XDG_RUNTIME_DIR"
    chmod 700 "$XDG_RUNTIME_DIR"
  fi
fi

if ! ls /dev/dri/renderD* >/dev/null 2>&1; then
  export WLR_RENDERER=pixman
  export WEBKIT_DISABLE_DMABUF_RENDERER=1
  export GSK_RENDERER=cairo
  export LIBGL_ALWAYS_SOFTWARE=1
fi

if ! systemctl is-active --quiet aion-core.service 2>/dev/null; then
  if ! curl -fsS http://127.0.0.1:8787/api/health >/dev/null 2>&1; then
    cd "$AION_HOME"
    nohup "$AION_HOME/.venv/bin/uvicorn" core.ai.server:app --host 127.0.0.1 --port 8787 >/opt/aion/logs/aion-server.log 2>&1 &
  fi
fi

exec dbus-run-session -- labwc -C "$AION_HOME/desktop/compositor" -s "$AION_HOME/desktop/compositor/autostart"
