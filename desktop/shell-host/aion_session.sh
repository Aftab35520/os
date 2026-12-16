#!/usr/bin/env bash
set -euo pipefail

export AION_HOME="${AION_HOME:-/opt/aion}"
export OLLAMA_MODELS="${OLLAMA_MODELS:-/opt/aion/data/ollama-models}"
export NO_AT_BRIDGE=0
export GTK_MODULES=gail:atk-bridge

if [ -x /opt/aion/tools/ollama/bin/ollama ] && ! pgrep -x ollama >/dev/null 2>&1; then
  nohup /opt/aion/tools/ollama/bin/ollama serve >/opt/aion/logs/ollama.log 2>&1 &
fi

if ! curl -fsS http://127.0.0.1:8787/api/health >/dev/null 2>&1; then
  cd "$AION_HOME"
  nohup "$AION_HOME/.venv/bin/uvicorn" core.ai.server:app --host 127.0.0.1 --port 8787 >/opt/aion/logs/aion-server.log 2>&1 &
  sleep 2
fi

if [ -z "${WAYLAND_DISPLAY:-}" ] && command -v labwc >/dev/null 2>&1; then
  exec labwc -C "$AION_HOME/desktop/compositor"
fi
