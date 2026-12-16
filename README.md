# AION — AI-Native Linux Operating System

AION is a modular, security-first AI-native Linux operating system built on Ubuntu 26.04 LTS (`x86_64`) with:

- **Permission Broker (`core/broker/`)**: Unprivileged AI isolation, explicit filesystem allowlists, OS-level protected-path denial (`/boot`, `/sys`, `/proc`, `/etc`, `~/.ssh`), `O_NOFOLLOW` + `realpath` symlink-escape protection, single-use parameter-bound approval tokens, rollback journal, and append-only audit logs.
- **Automatic Hardware Detection & Model Optimizer (`core/hardware/`)**: Startup detection of CPU, RAM, and NVIDIA (CUDA) / AMD (ROCm) / Intel (SYCL/Vulkan) GPUs; OOM-safe dynamic model selection; hybrid GPU+CPU offload; hysteresis-based GPU failure fallback & recovery; and manual override persistence.
- **AI Intelligence Engine (`core/ai/`)**: Provider abstraction (`OllamaProvider` + fast deterministic router + SQLite conversation memory + FastAPI service).
- **Real-Time Screen Awareness (`core/screen/`)**: Event-driven AT-SPI2 & Wayland state observer with automatic redaction of password/authentication UI fields.
- **System Managers (`managers/`)**: Policy-scoped File Manager, Resource Monitor, App Manager, and Settings Manager.
- **Task Automation Engine (`core/automation/`)**: Multi-step workflows with previews, confirmation gates, cancellation, and history.
- **AION Desktop Shell (`desktop/`)**: `labwc` Wayland compositor config + frosted-glass React/TypeScript Desktop Environment (Taskbar, Start Menu, Window Manager, AI Command Center, File Manager, Resource Monitor, and Settings with AI Hardware Status).

## Running Tests

```bash
cd /opt/aion
/opt/aion/.venv/bin/pytest -v
```
