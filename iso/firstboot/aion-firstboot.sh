#!/usr/bin/env bash
set -euo pipefail
STAMP="/var/lib/aion/.firstboot_done"
mkdir -p /var/lib/aion /opt/aion/logs /opt/aion/data /opt/aion/run

if [ -f "$STAMP" ]; then
  exit 0
fi

getent group aion-ipc >/dev/null 2>&1 || groupadd --system aion-ipc
id -u aion-ai >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin --gid aion-ipc aion-ai
id -u aion-broker >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin --gid aion-ipc aion-broker

if command -v apparmor_parser >/dev/null 2>&1 && [ -f /opt/aion/config/apparmor/aion-ai ]; then
  apparmor_parser -r /opt/aion/config/apparmor/aion-ai || true
fi

if [ -x /opt/aion/.venv/bin/python ]; then
  cd /opt/aion
  PYTHONPATH=. /opt/aion/.venv/bin/python -c "from core.hardware import HardwareDetector, ModelOptimizer; p=HardwareDetector().detect_all(); print(ModelOptimizer().select_plan(p).model_dump_json())" > /opt/aion/data/firstboot_hardware_plan.json || true
fi

touch "$STAMP"
echo "AION first-boot initialization complete."
