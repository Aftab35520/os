# AION OS — ARM64 (`aarch64`) Build & Testing Guide

## 1. Architecture Separation

AION keeps `amd64` and `arm64` build pipelines and artifacts completely independent:

| Target | ISO Builder | Installer | Output ISO |
| :--- | :--- | :--- | :--- |
| `amd64` | `iso/build-iso.sh` | `iso/installer/aion-install.sh` | `dist/aion-os-0.3.0-amd64.iso` |
| `arm64` | `iso/build-iso-arm64.sh` | `iso/installer/aion-install-arm64.sh` | `dist/aion-os-0.3.0-arm64.iso` |

## 2. Cross-Building ARM64 on an x86-64 Host

Install host cross-build and ARM64 QEMU emulation packages (does not modify the host kernel or bootloader):

```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  debootstrap xorriso squashfs-tools dosfstools mtools zstd \
  qemu-user qemu-user-binfmt qemu-system-arm qemu-efi-aarch64
```

Build the UEFI-bootable ARM64 ISO (uses RAM-backed `tmpfs` at `/tmp/aion-iso-work-arm64`):

```bash
sudo /opt/aion/iso/build-iso-arm64.sh /opt/aion/dist/aion-os-0.3.0-arm64.iso
```

## 3. Booting & Testing in QEMU (`aarch64` UEFI)

```bash
qemu-system-aarch64 \
  -machine virt -cpu cortex-a72 -m 2048 -smp 4 \
  -drive if=pflash,format=raw,readonly=on,file=/usr/share/AAVMF/AAVMF_CODE.fd \
  -drive if=none,id=cd,file=/opt/aion/dist/aion-os-0.3.0-arm64.iso,format=raw,readonly=on \
  -device virtio-scsi-pci,id=scsi -device scsi-cd,drive=cd \
  -nographic
```

Default live credentials: `aion` / `aion`.

## 4. ARM64 Hardware Detection & Limitations

- **CPU & SIMD:** `core/hardware/detector.py` parses ARM64 `/proc/cpuinfo` (`Features`, `CPU implementer`, `CPU part`), `/proc/device-tree/model`, and `lscpu` to detect `aarch64` cores and SIMD capabilities (`asimd`/NEON, `sve`, `sve2`, `asimddp`, `i8mm`, `bf16`, `fphp`).
- **Windows-on-ARM Hardware (Snapdragon / Qualcomm PCs):** Generic UEFI ARM64 hardware and VMs boot directly with Ubuntu's `linux-image-virtual` kernel. Specific Windows-on-ARM laptops (e.g., Snapdragon X Elite/Plus, ThinkPad X13s, Surface ARM) often require SoC-specific DeviceTree (`.dtb`) files, Qualcomm firmware blobs, and platform kernel patches for internal display, Wi-Fi, audio, and Adreno GPU acceleration.
- **On-Demand AI Weights & Voice Wheels:** To keep the ARM64 ISO compact (`595 MB`), `ollama` (`0.40.22` ARM64 binary) is bundled while model weights are pulled on demand (`ollama pull <model>`), and `faster-whisper`/`piper-tts` can be added into `/opt/aion/.venv` on the target device.
- **Verification Scope:** Verified in `qemu-system-aarch64` (`Cortex-A72` + `AAVMF_CODE.fd`), not on physical ARM64 laptop hardware.
