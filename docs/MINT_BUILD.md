# AION OS 1.0 (Mint Edition) — Build, Installation & Verification Guide

## Overview
AION OS 1.0 merges the AION Intelligence Core, Security Permission Broker, Hardware Optimizer, Speech Stack, and Zero-Screenshot AT-SPI2 UI Awareness into a customized **Linux Mint 22.3 Cinnamon** distribution (`x86_64` / `amd64`).

## Architecture & Branding
- **Base Distribution:** Linux Mint 22.3 Cinnamon (`noble` package ecosystem)
- **Design System:** Dark-first (`#101820` deep bg, `#1C2935` secondary surface, `#0FB6A8` teal accent, `#E8F0F2` primary text, `#8B9BA8` secondary text) via native GTK3/GTK4/libadwaita/Cinnamon `AION-Dark` and `AION-Light` themes (`usr/share/themes/AION-*`).
- **Desktop Integration:**
  - Bottom taskbar with custom `AION` Start button, pinned launcher (`mintinstall`, `nemo`, `firefox`, `aion-command-center`), and live `aion@aion-os` Cinnamon panel applet.
  - Native GTK3 + WebKit2 (`4.1`) **AION AI Command Center** (`mint/aion-center/aion_center.py`) connecting to `http://127.0.0.1:8787/?mode=center` (`Ctrl+Alt+A` or `Super+Space`).
  - Nemo right-click action (`ask-aion.nemo_action`), LightDM Slick Greeter branding, AION Plymouth boot splash, and `aion-welcome.py` first-boot hardware & Wine compatibility hub.
- **Software Ecosystem:** Native Mint **Software Manager (`mintinstall`)**, **APT**, **Flatpak / Flathub**, **AppImage**, and **Wine / winetricks** for compatible Windows `.exe` binaries (with honest compatibility guidance via `app.compat_check` and approval-gated `app.run_windows_exe`).
- **Security Broker:** Enforces strict allowlists/denylists (`config/policy.yaml`) blocking `/boot`, `/boot/efi`, `/sys`, `/proc`, `.ssh`, `.aws`, `.gnupg`, and raw root shell; requires explicit approval only for high-risk actions (`fs.delete`, `app.install`, `app.uninstall`, `proc.terminate`, `app.run_windows_exe`).

## Reproducible Build Instructions (Fresh Ubuntu/Mint x86_64 Host)
1. Install host tools: `xorriso`, `squashfs-tools`, `qemu-system-x86`, `ovmf`.
2. Download official `linuxmint-22.3-cinnamon-64bit.iso`, verify SHA-256, extract ISO tree to `/opt/aion-mint-build/iso`, and unpack `casper/filesystem.squashfs` to `/opt/aion-mint-build/rootfs`.
3. Install `AION-Dark`/`AION-Light` themes, branding, Plymouth splash (`aion`), Slick Greeter config, Cinnamon applet (`aion@aion-os`), Nemo action, `zz_99_aion.gschema.override`, `wine`, `flatpak`, `espeak-ng`, `ffmpeg`, `gir1.2-webkit2-4.1`, `gir1.2-atspi-2.0`, Python 3.12 venv + AION runtime, `ollama` CPU/GPU binary, and systemd units (`aion-firstboot`, `aion-ollama`, user `aion-core`).
4. Run:
   ```bash
   sudo /opt/aion/iso/build-mint-iso.sh /opt/aion/dist/aion-mint-os-0.5.0-amd64.iso
   ```

## Installation Instructions (VirtualBox / UEFI PC)
1. **VirtualBox / Physical USB:** Attach `aion-mint-os-0.5.0-amd64.iso` (Enable EFI recommended; also supports legacy BIOS via ISOLINUX hybrid MBR), allocate at least 4 GiB RAM and 20 GiB disk.
2. Boot **Start AION OS 1.0 (Mint Edition)** into the live Cinnamon desktop.
3. Click **Install AION OS** on the desktop or inside **AION Welcome** to launch Ubiquity and install to disk.
4. On first login, open **AION Welcome** or run `ollama pull <recommended-model>` in AI Command Center when online to download local LLM weights for your detected hardware.

## Known Limitations
- **Local LLM Weights Not Pre-Bundled in ISO:** Keep ISO compact (`3.6 GB`); deterministic AI actions, AT-SPI2 UI awareness, resource monitoring, and file automation work offline immediately, while generative LLM chat downloads the hardware-matched Ollama model on first run (or uses any pre-pulled model).
- **VirtualBox/QEMU WebKit2 Software Mode:** `aion_center.py` defaults to software WebKit2 rendering (`AION_WEBKIT_HW!=1`) to avoid blank DMABUF surfaces inside VM GPUs.
- **Windows `.exe` Compatibility:** Wine/Bottles run many standard Windows utilities, whereas DRM/anti-cheat software and Microsoft 365/Adobe installers require a licensed KVM/QEMU Windows VM.
- **ARM64 Note:** Linux Mint does not publish an official ARM64 desktop edition; ARM64 builds remain separate from this `amd64` Mint ISO (`dist/aion-os-0.4.0-amd64.iso` preserved intact).
