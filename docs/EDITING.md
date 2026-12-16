# How to Edit & Rebuild AION OS on Another VPS or PC

## 1. Clone from GitHub

```bash
sudo mkdir -p /opt/aion && sudo chown -R "$USER:$USER" /opt/aion
git clone https://github.com/Aftab35520/os.git /opt/aion
cd /opt/aion
```

## 2. Project Map (Where to Make Changes)

- **Security Policy & Broker:** `config/policy.yaml`, `config/apparmor/aion-ai`, `core/broker/`
- **Hardware Detection & Model Optimizer:** `core/hardware/{detector.py,optimizer.py,monitor.py}`
- **AI Engine, Streaming & Intent Router:** `core/ai/{engine.py,router.py,providers.py,server.py}`
- **Voice (Whisper STT / Piper TTS):** `core/voice/service.py`
- **Screen Awareness (AT-SPI2):** `core/screen/observer.py`
- **System Managers:** `managers/{files,apps,resources,settings}/manager.py`
- **Task Automation:** `core/automation/engine.py`
- **Desktop UI (React + TypeScript):** `desktop/ui/src/`
- **ISO Builder, Installer, First-Boot & Recovery:** `iso/`

## 3. Setup Dev Environment on a Fresh Ubuntu 26.04 VPS

```bash
python3 -m venv --system-site-packages /opt/aion/.venv
/opt/aion/.venv/bin/pip install fastapi uvicorn pydantic httpx aiosqlite pytest python-multipart faster-whisper piper-tts
```

If editing the frontend (`desktop/ui/`):
```bash
cd /opt/aion/desktop/ui
npm install
npm run build   # outputs static bundle to desktop/ui/dist/ served by core/ai/server.py
```

## 4. Test Locally Before Pushing

```bash
cd /opt/aion
/opt/aion/.venv/bin/pytest -v
```

## 5. Rebuild & Verify Bootable ISO

```bash
sudo /opt/aion/iso/build-iso.sh /opt/aion/dist/aion-os-0.3.0-amd64.iso
qemu-system-x86_64 -cpu max -m 2048 -smp 2 -cdrom /opt/aion/dist/aion-os-0.3.0-amd64.iso -nographic
```

## 6. Push Your Edits Back to GitHub

```bash
cd /opt/aion
git status
git add -A
git commit -m "Describe your change"
git push origin main
```
