# Phase 1 — AION OS Audit & Linux Mint Cinnamon Migration Report

**Audited Host:** `54.86.157.186` (`Ubuntu 26.04.1 LTS`, `x86_64`, `30 GiB` RAM, `6.7 GB` root disk with `1.1 GB` free, `16 GB` `tmpfs` on `/tmp`).
**Existing ISOs Preserved:**
- `/opt/aion/dist/aion-os-0.4.0-amd64.iso` (`824 MB` on VPS; `0.3.0-amd64` + `0.3.0-arm64` + `0.4.0-amd64` backed up locally).

## 1. Components Reusable Directly
- `core/broker/` (`policy.py`, `approvals.py`, `audit.py`, `rollback.py`, `broker.py`): OS-independent Python security enforcement, path canonicalization, single-use approvals, rollback, and JSONL/SQLite audit logs.
- `core/hardware/` (`detector.py`, `optimizer.py`, `monitor.py`): CPU/RAM/GPU detection (x86_64 & ARM64, NVIDIA/AMD/Intel) and fallback/recovery state machine.
- `core/ai/` (`engine.py`, `providers.py`, `memory.py`, `router.py`, `server.py`): Ollama HTTP client, streaming SSE, SQLite memory, and fast intent router.
- `core/voice/` (`service.py`): `faster-whisper` STT + `piper-tts` + English/Hindi/Hinglish detection + barge-in.
- `core/automation/` (`engine.py`): Multi-step workflow DAG with cancellation and history.
- `core/events/` (`monitor.py`): Broker + journald + resource + window event aggregator.

## 2. Components Requiring Modification for Linux Mint Cinnamon
- `core/screen/observer.py`: Bind to Cinnamon's X11/AT-SPI2 (`org.a11y.Bus` / `Muffin` / `libwnck` / Cinnamon D-Bus `org.Cinnamon`) and subscribe to real-time focus/window/text/state events.
- `managers/apps/manager.py`: Integrate APT/Mint `mintinstall`, Flatpak (`flatpak list/install/update/uninstall`), Snap (if enabled), and AppImage discovery alongside `.desktop` scanning.
- `managers/settings/manager.py`: Drive Cinnamon `gsettings` (`org.cinnamon.desktop.*`, `org.cinnamon.theme`, Night Light `redshift`, `nmcli`, `bluetoothctl`, `wpctl`/`pactl`, `xrandr`/Cinnamon display D-Bus).
- `desktop/ui/`: Narrow from full desktop shell replacement into a dedicated **AION AI Command Center** desktop window + optional Cinnamon panel applet (`~/.local/share/cinnamon/applets/aion@aion-os/`) themed with `#0FB6A8`, `#101820`, `#1C2935`.

## 3. Components to Replace with Mature Linux Mint Functionality
- `desktop/compositor/` (`labwc`) & `desktop/shell-host/` (`aion_shell.py` fullscreen taskbar/start-menu shell) → Replaced by **Cinnamon Desktop**, **Nemo**, **Cinnamon Menu**, **Cinnamon Panel/Tray/Notifications**, **LightDM/Slick Greeter**, **mintinstall**, **mintupdate**, **mintdrivers**, and **Cinnamon Settings** themed with an AION GTK3/GTK4/Cinnamon theme (`#0FB6A8`).
- Custom React `FileManager` & `SettingsApp` desktop shell windows → Replaced by **Nemo** and **Cinnamon Settings** (while retaining AION Command Center + Hardware/Audit tabs).

## 4. Incomplete Components
- Native Cinnamon GTK3/Cinnamon theme (`#101820` / `#1C2935` / `#0FB6A8`), Cinnamon panel applet, Plymouth boot splash, Slick Greeter theme, Mint Welcome integration, and Wine/Bottles/Proton guided `.exe` launcher have not yet been built.

## 5. Dependency Conflicts & ABI Findings
- **Python Version Mismatch:** The AWS VPS host runs Ubuntu 26.04 (`Python 3.14`), whereas **Linux Mint 22.3 "Zena" / 22.x** is based on **Ubuntu 24.04 LTS Noble (`Python 3.12`)**. Host `.venv` binary wheels (`pydantic_core`, `ctranslate2`, `onnxruntime`, `numpy`) cannot be copied across Python 3.14 ↔ 3.12; the Mint ISO chroot must install/build a dedicated `Python 3.12` `.venv`.
- **Desktop Display Stack:** Linux Mint 22.x Cinnamon defaults to X11/Muffin (experimental Wayland), whereas the current AION prototype targeted `labwc` Wayland. `at-spi2-core` works reliably on Cinnamon X11 with `GTK_MODULES=gail:atk-bridge`.

## 6. Security Concerns
- `policy.yaml` must keep `/boot`, `/boot/efi`, `/sys`, `/proc`, `/etc`, `/usr`, `/dev`, `/root`, `.ssh`, `.aws`, `.gnupg`, and `.env` strictly blocked even when relaxing confirmation prompts for low-risk reversible user actions.
- Cinnamon `pkexec`/Polkit rules and `sudo` must never be granted to `aion-ai`; package installs (`mintinstall`/APT/Flatpak) and process kills remain gated by `ApprovalStore`.

## 7. Build & Hardware Compatibility Issues (CRITICAL STORAGE BLOCKER)
- **Upstream Linux Mint Cinnamon ISO Size:** `linuxmint-22.3-cinnamon-64bit.iso` is **`3,091,660,800` bytes (`2.88 GiB`)** (unpacked rootfs ~`8–9 GB`).
- **Current AWS VPS Root Disk:** `/dev/root` is **`6.7 GB` total with only `1.1 GB` free**.
- **Impact:** A Linux Mint Cinnamon-based AION ISO (`~3.1–3.4 GB`) **cannot fit on the current `6.7 GB` EBS volume** alongside the existing OS and `aion-os-0.4.0-amd64.iso` (`824 MB`). Building the Linux Mint ISO requires expanding or attaching an EBS volume of **at least `30–40 GB`** mounted for `/opt/aion-build` and `/opt/aion/dist`.
- **ARM64 Note:** Official Linux Mint Cinnamon does **not** ship ARM64 installation ISOs; ARM64 must continue using an Ubuntu/Debian `aarch64` base (preserving existing `iso/build-iso-arm64.sh`).
