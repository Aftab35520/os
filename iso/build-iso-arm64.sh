#!/usr/bin/env bash
set -euo pipefail

WORK="/tmp/aion-iso-work-arm64"
ROOTFS="$WORK/rootfs"
ISO_DIR="$WORK/iso"
TMP_ISO="$WORK/aion-os-0.3.0-arm64.iso"
OUT_ISO="${1:-/opt/aion/dist/aion-os-0.3.0-arm64.iso}"
MIRROR="${MIRROR:-http://ports.ubuntu.com/ubuntu-ports/}"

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

command -v qemu-aarch64 >/dev/null || { echo "qemu-aarch64 missing (install qemu-user qemu-user-binfmt)"; exit 1; }

echo "[1/7] Preparing clean exec/dev tmpfs build workspace at $WORK..."
mountpoint -q "$WORK" && umount -lf "$WORK" || true
rm -rf "$WORK"
mkdir -p "$WORK"
mount -t tmpfs -o size=6G,exec,dev,suid tmpfs "$WORK"
mkdir -p "$ROOTFS" "$ISO_DIR/live" "$ISO_DIR/boot/grub" "$ISO_DIR/EFI/BOOT" "$(dirname "$OUT_ISO")"

echo "[2/7] Cross-bootstrapping Ubuntu 26.04 (resolute) ARM64 stage 1..."
debootstrap --arch=arm64 --variant=minbase --foreign resolute "$ROOTFS" "$MIRROR"
cp /usr/bin/qemu-aarch64 "$ROOTFS/usr/bin/qemu-aarch64"

echo "[3/7] Running ARM64 second-stage bootstrap via qemu-aarch64..."
chroot "$ROOTFS" /debootstrap/debootstrap --second-stage

cat <<'SOURCES' > "$ROOTFS/etc/apt/sources.list.d/ubuntu.sources"
Types: deb
URIs: http://ports.ubuntu.com/ubuntu-ports/
Suites: resolute resolute-updates
Components: main universe
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
SOURCES

echo "aion-os-arm64" > "$ROOTFS/etc/hostname"
cat <<'HOSTS' > "$ROOTFS/etc/hosts"
127.0.0.1 localhost
127.0.1.1 aion-os-arm64
HOSTS

for d in dev dev/pts proc sys run; do
  mkdir -p "$ROOTFS/$d"
  mount --bind "/$d" "$ROOTFS/$d"
done

echo "[4/7] Installing ARM64 Linux kernel, live-boot, GRUB EFI, Wayland, and Python..."
chroot "$ROOTFS" env DEBIAN_FRONTEND=noninteractive apt-get update -qq
chroot "$ROOTFS" env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
  linux-image-virtual live-boot systemd-sysv udev kmod dbus \
  network-manager sudo ca-certificates curl iproute2 iputils-ping \
  grub-efi-arm64-bin grub2-common parted dosfstools squashfs-tools \
  labwc xwayland seatd at-spi2-core gir1.2-atspi-2.0 python3-gi \
  python3 python3-pip python3-venv python3-psutil python3-yaml fonts-dejavu-core

echo "[5/7] Installing ARM64-native AION Python environment, Ollama ARM64, and source..."
chroot "$ROOTFS" bash -c '
  id -u aion >/dev/null 2>&1 || useradd -m -s /bin/bash -G sudo,video,audio,plugdev aion
  echo "aion:aion" | chpasswd
  echo "root:aion" | chpasswd
  getent group aion-ipc >/dev/null 2>&1 || groupadd --system aion-ipc
  id -u aion-ai >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin --gid aion-ipc aion-ai
  id -u aion-broker >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin --gid aion-ipc aion-broker
'

mkdir -p "$ROOTFS/opt/aion/tools/ollama"
tar -C /opt/aion --anchored \
  --exclude='./.venv' \
  --exclude='./tools' \
  --exclude='./data' \
  --exclude='./logs' \
  --exclude='./run' \
  --exclude='./desktop/ui/node_modules' \
  --exclude='./dist' \
  --exclude='./.git' \
  --exclude='./.pytest_cache' \
  -cf - . | tar -C "$ROOTFS/opt/aion" -xf -

curl -fsSL https://github.com/ollama/ollama/releases/latest/download/ollama-linux-arm64.tar.zst -o "$WORK/ollama-arm64.tar.zst"
tar --zstd -xf "$WORK/ollama-arm64.tar.zst" -C "$ROOTFS/opt/aion/tools/ollama" --exclude='lib/ollama/cuda_*'
rm -f "$WORK/ollama-arm64.tar.zst"

chroot "$ROOTFS" python3 -m venv --system-site-packages /opt/aion/.venv
chroot "$ROOTFS" /opt/aion/.venv/bin/pip install --no-cache-dir -q fastapi uvicorn pydantic httpx aiosqlite python-multipart

mkdir -p "$ROOTFS/opt/aion/logs" "$ROOTFS/opt/aion/data" "$ROOTFS/opt/aion/run" "$ROOTFS/home/aion/"{Documents,Downloads,Desktop,Projects}
chroot "$ROOTFS" chown -R aion:aion /opt/aion/data /opt/aion/logs /opt/aion/run /home/aion

cat <<'SVC' > "$ROOTFS/etc/systemd/system/aion-firstboot.service"
[Unit]
Description=AION ARM64 First-Boot Security & Hardware Initialization
After=local-fs.target
Before=aion-core.service

[Service]
Type=oneshot
ExecStart=/opt/aion/iso/firstboot/aion-firstboot.sh
RemainAfterExit=yes

[Install]
WantedBy=multi-user.target
SVC

cat <<'SVC' > "$ROOTFS/etc/systemd/system/aion-core.service"
[Unit]
Description=AION Core OS Intelligence & Permission Broker (ARM64)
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

chroot "$ROOTFS" systemctl enable NetworkManager seatd aion-firstboot.service aion-core.service || true

echo "[6/7] Building UEFI ARM64 bootloader (BOOTAA64.EFI) and compressing SquashFS..."
chroot "$ROOTFS" grub-mkimage -O arm64-efi -p /boot/grub -o /tmp/BOOTAA64.EFI \
  part_gpt part_msdos fat iso9660 normal linux boot configfile search search_fs_uuid search_label all_video efi_gop
mv "$ROOTFS/tmp/BOOTAA64.EFI" "$ISO_DIR/EFI/BOOT/BOOTAA64.EFI"

dd if=/dev/zero of="$ISO_DIR/boot/grub/efiboot.img" bs=1M count=8 status=none
mkfs.vfat "$ISO_DIR/boot/grub/efiboot.img" >/dev/null
mmd -i "$ISO_DIR/boot/grub/efiboot.img" ::/EFI ::/EFI/BOOT
mcopy -i "$ISO_DIR/boot/grub/efiboot.img" "$ISO_DIR/EFI/BOOT/BOOTAA64.EFI" ::/EFI/BOOT/BOOTAA64.EFI

chroot "$ROOTFS" apt-get clean
rm -rf "$ROOTFS/var/lib/apt/lists/"* "$ROOTFS/tmp/"* "$ROOTFS/var/tmp/"*
for m in "$ROOTFS/dev/pts" "$ROOTFS/dev" "$ROOTFS/proc" "$ROOTFS/sys" "$ROOTFS/run"; do
  mountpoint -q "$m" && umount -lf "$m"
done

cp "$ROOTFS"/boot/vmlinuz-* "$ISO_DIR/live/vmlinuz"
cp "$ROOTFS"/boot/initrd.img-* "$ISO_DIR/live/initrd"
mksquashfs "$ROOTFS" "$ISO_DIR/live/filesystem.squashfs" -comp zstd -Xcompression-level 12 -noappend -wildcards -e "var/cache/apt/*"

cat <<'GRUB' > "$ISO_DIR/boot/grub/grub.cfg"
set default=0
set timeout=3

menuentry "AION OS 0.3.0 ARM64 (Live AI-Native Linux)" {
    linux /live/vmlinuz boot=live components quiet console=tty0 console=ttyAMA0,115200n8
    initrd /live/initrd
}

menuentry "AION OS 0.3.0 ARM64 (Recovery / Safe Shell)" {
    linux /live/vmlinuz boot=live components systemd.unit=rescue.target console=tty0 console=ttyAMA0,115200n8
    initrd /live/initrd
}
GRUB

echo "[7/7] Assembling UEFI ARM64 ISO via xorriso..."
xorriso -as mkisofs \
  -R -J -V "AION_ARM64" \
  -e boot/grub/efiboot.img -no-emul-boot \
  -append_partition 2 0xef "$ISO_DIR/boot/grub/efiboot.img" \
  -o "$TMP_ISO" "$ISO_DIR"

ISO_SIZE_KB=$(du -k "$TMP_ISO" | awk '{print $1}')
AVAIL_KB=$(df -k "$(dirname "$OUT_ISO")" | awk 'NR==2 {print $4}')
echo "Built TMP_ISO=${ISO_SIZE_KB}KB, Target Free=${AVAIL_KB}KB"
if [ "$ISO_SIZE_KB" -ge "$((AVAIL_KB - 51200))" ]; then
  echo "ERROR: Insufficient free space on target filesystem for $OUT_ISO!"
  exit 1
fi

mv "$TMP_ISO" "$OUT_ISO"
sha256sum "$OUT_ISO" > "${OUT_ISO}.sha256"
ls -lh "$OUT_ISO"
cat "${OUT_ISO}.sha256"
