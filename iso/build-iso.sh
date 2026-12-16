#!/usr/bin/env bash
set -euo pipefail

WORK="/tmp/aion-iso-work"
ROOTFS="$WORK/rootfs"
ISO_DIR="$WORK/iso"
TMP_ISO="$WORK/aion-os-0.4.0-amd64.iso"
OUT_ISO="${1:-/opt/aion/dist/aion-os-0.4.0-amd64.iso}"
MIRROR="${MIRROR:-http://us-east-1.ec2.archive.ubuntu.com/ubuntu/}"

cleanup() {
  set +e
  for m in "$ROOTFS/dev/pts" "$ROOTFS/dev" "$ROOTFS/proc" "$ROOTFS/sys" "$ROOTFS/run"; do
    mountpoint -q "$m" && umount -lf "$m"
  done
  mountpoint -q "$WORK" && umount -lf "$WORK"
}
trap cleanup EXIT

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with sudo: sudo $0 [output.iso]"
  exit 1
fi

echo "[1/6] Preparing clean tmpfs build directory at $WORK..."
mountpoint -q "$WORK" && umount -lf "$WORK" || true
rm -rf "$WORK"
mkdir -p "$WORK"
mount -t tmpfs -o size=8G,exec,dev,suid tmpfs "$WORK"
mkdir -p "$ROOTFS" "$ISO_DIR/live" "$ISO_DIR/boot/grub" "$(dirname "$OUT_ISO")"

echo "[2/6] Bootstrapping Ubuntu 26.04 (resolute) base system..."
debootstrap --arch=amd64 --variant=minbase resolute "$ROOTFS" "$MIRROR"

cat <<'SOURCES' > "$ROOTFS/etc/apt/sources.list.d/ubuntu.sources"
Types: deb
URIs: http://us-east-1.ec2.archive.ubuntu.com/ubuntu/
Suites: resolute resolute-updates
Components: main universe
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
SOURCES

echo "aion-os" > "$ROOTFS/etc/hostname"
cat <<'HOSTS' > "$ROOTFS/etc/hosts"
127.0.0.1 localhost
127.0.1.1 aion-os
HOSTS

for d in dev dev/pts proc sys run; do
  mkdir -p "$ROOTFS/$d"
  mount --bind "/$d" "$ROOTFS/$d"
done

echo "[3/6] Installing Linux kernel, live-boot, Wayland compositor, WebKitGTK 6.0, and AION deps..."
chroot "$ROOTFS" env DEBIAN_FRONTEND=noninteractive apt-get update -qq
chroot "$ROOTFS" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  linux-image-virtual live-boot systemd-sysv udev kmod dbus dbus-user-session \
  network-manager sudo ca-certificates curl iproute2 iputils-ping \
  grub-efi-amd64-bin grub-pc-bin parted dosfstools squashfs-tools \
  labwc xwayland seatd libgl1-mesa-dri at-spi2-core gir1.2-atspi-2.0 \
  gir1.2-gtk-4.0 gir1.2-webkit-6.0 adwaita-icon-theme foot xdg-utils \
  python3 python3-gi python3-psutil python3-yaml fonts-dejavu-core

echo "[4/6] Configuring users, graphical auto-login, security isolation, and AION services..."
chroot "$ROOTFS" bash -c '
  id -u aion >/dev/null 2>&1 || useradd -m -s /bin/bash -G sudo,video,audio,input,render,plugdev aion
  echo "aion:aion" | chpasswd
  echo "root:aion" | chpasswd
  getent group aion-ipc >/dev/null 2>&1 || groupadd --system aion-ipc
  id -u aion-ai >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin --gid aion-ipc aion-ai
  id -u aion-broker >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin --gid aion-ipc aion-broker
'

mkdir -p "$ROOTFS/opt/aion"
tar -C /opt/aion --anchored \
  --exclude='./data/ollama-models' \
  --exclude='./data/voice_models' \
  --exclude='./desktop/ui/node_modules' \
  --exclude='./dist' \
  --exclude='./.git' \
  --exclude='./.pytest_cache' \
  --exclude='./logs/*' \
  --exclude='./data/*.db*' \
  -cf - . | tar -C "$ROOTFS/opt/aion" -xf -

mkdir -p "$ROOTFS/opt/aion/logs" "$ROOTFS/opt/aion/data" "$ROOTFS/opt/aion/run" "$ROOTFS/home/aion/"{Documents,Downloads,Desktop,Projects}

cat <<'PROFILE' > "$ROOTFS/home/aion/.bash_profile"
[ -f ~/.bashrc ] && . ~/.bashrc
if [ -z "${WAYLAND_DISPLAY:-}" ] && [ "$(tty 2>/dev/null || true)" = "/dev/tty1" ]; then
  exec /opt/aion/desktop/shell-host/aion_session.sh
fi
PROFILE

chroot "$ROOTFS" chown -R aion:aion /opt/aion/data /opt/aion/logs /opt/aion/run /home/aion

cat <<'SVC' > "$ROOTFS/etc/systemd/system/aion-firstboot.service"
[Unit]
Description=AION First-Boot Security & Hardware Initialization
After=local-fs.target
Before=aion-core.service

[Service]
Type=oneshot
ExecStart=/opt/aion/iso/firstboot/aion-firstboot.sh
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
SVC

cat <<'SVC' > "$ROOTFS/etc/systemd/system/aion-ollama.service"
[Unit]
Description=AION Local Ollama Inference Daemon
After=local-fs.target aion-firstboot.service

[Service]
Type=simple
User=aion
Group=aion
Environment=OLLAMA_MODELS=/opt/aion/data/ollama-models
ExecStart=/opt/aion/tools/ollama/bin/ollama serve
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
SVC

cat <<'SVC' > "$ROOTFS/etc/systemd/system/aion-core.service"
[Unit]
Description=AION Core OS Intelligence & Permission Broker
After=network.target dbus.service aion-firstboot.service

[Service]
Type=simple
User=aion
Group=aion
WorkingDirectory=/opt/aion
Environment=PYTHONPATH=/opt/aion
Environment=HOME=/home/aion
ExecStart=/opt/aion/.venv/bin/uvicorn core.ai.server:app --host 127.0.0.1 --port 8787
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
SVC

mkdir -p "$ROOTFS/etc/systemd/system/getty@tty1.service.d"
cat <<'AUTOLOGIN' > "$ROOTFS/etc/systemd/system/getty@tty1.service.d/override.conf"
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin aion --noclear %I $TERM
AUTOLOGIN

chroot "$ROOTFS" systemctl enable NetworkManager seatd aion-firstboot.service aion-ollama.service aion-core.service || true

chroot "$ROOTFS" apt-get clean
rm -rf "$ROOTFS/var/lib/apt/lists/"* "$ROOTFS/tmp/"* "$ROOTFS/var/tmp/"*
for m in "$ROOTFS/dev/pts" "$ROOTFS/dev" "$ROOTFS/proc" "$ROOTFS/sys" "$ROOTFS/run"; do
  mountpoint -q "$m" && umount -lf "$m"
done

echo "[5/6] Compressing root filesystem into SquashFS and extracting kernel/initrd..."
cp "$ROOTFS"/boot/vmlinuz-* "$ISO_DIR/live/vmlinuz"
cp "$ROOTFS"/boot/initrd.img-* "$ISO_DIR/live/initrd"
mksquashfs "$ROOTFS" "$ISO_DIR/live/filesystem.squashfs" -comp zstd -Xcompression-level 9 -noappend -wildcards -e "var/cache/apt/*"

cat <<'GRUB' > "$ISO_DIR/boot/grub/grub.cfg"
set default=0
set timeout=3

menuentry "AION OS 0.4.0 (Live Graphical AI Desktop)" {
    linux /live/vmlinuz boot=live components quiet console=tty0 console=ttyS0,115200n8
    initrd /live/initrd
}

menuentry "AION OS 0.4.0 (Recovery / Safe Shell)" {
    linux /live/vmlinuz boot=live components systemd.unit=rescue.target console=tty0 console=ttyS0,115200n8
    initrd /live/initrd
}
GRUB

echo "[6/6] Assembling hybrid UEFI + BIOS bootable ISO..."
grub-mkrescue -o "$TMP_ISO" "$ISO_DIR" -- -volid "AION_OS"
test -s "$TMP_ISO" && rm -f /opt/aion/dist/aion-os-0.3.0-amd64.iso* && mv -f "$TMP_ISO" "$OUT_ISO"
sha256sum "$OUT_ISO" > "${OUT_ISO}.sha256"
ls -lh "$OUT_ISO"
cat "${OUT_ISO}.sha256"
