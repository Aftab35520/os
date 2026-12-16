# AION OS — Fresh Server Rebuild & Disaster Recovery Guide

## 1. Prerequisites (Ubuntu 26.04 LTS amd64)

- Minimum **20 GB** free disk space (or **4 GB+** root disk paired with **16 GB RAM `tmpfs`** on `/tmp`).
- System packages:
  ```bash
  sudo apt-get update
  sudo apt-get install -y --no-install-recommends \
    python3-pip python3.14-venv python3-psutil python3-gi gir1.2-atspi-2.0 at-spi2-core \
    labwc wayvnc apparmor-utils debootstrap xorriso squashfs-tools \
    grub-efi-amd64-bin grub-pc-bin dosfstools mtools qemu-system-x86 ovmf zstd
  ```

## 2. Clone & Install Runtime

```bash
sudo mkdir -p /opt/aion && sudo chown -R "$USER:$USER" /opt/aion
git clone https://github.com/Aftab35520/os.git /opt/aion
cd /opt/aion
python3 -m venv --system-site-packages /opt/aion/.venv
/opt/aion/.venv/bin/pip install fastapi uvicorn pydantic httpx aiosqlite pytest python-multipart faster-whisper piper-tts
```

Install Node.js 22 LTS and build the AION Desktop UI:

```bash
cd /opt/aion/desktop/ui
npm install
npm run build
```

Install Ollama (CPU/Vulkan or full release) and pull an initial model:

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:0.5b   # or llama3.2:3b / llama3.1:8b per hardware
```

## 3. Run Full Verification Suite

```bash
cd /opt/aion
/opt/aion/.venv/bin/pytest -v
```

## 4. Build Bootable ISO

```bash
sudo /opt/aion/iso/build-iso.sh /opt/aion/dist/aion-os-0.3.0-amd64.iso
```

## 5. Test in QEMU (UEFI & BIOS)

```bash
# BIOS boot
qemu-system-x86_64 -m 2048 -smp 2 -cdrom /opt/aion/dist/aion-os-0.3.0-amd64.iso -nographic

# UEFI boot
qemu-system-x86_64 -m 2048 -smp 2 -bios /usr/share/ovmf/OVMF.fd -cdrom /opt/aion/dist/aion-os-0.3.0-amd64.iso -nographic
```
