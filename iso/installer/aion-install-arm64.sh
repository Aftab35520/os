#!/usr/bin/env bash
set -euo pipefail
TARGET_DISK="${1:-}"
if [ -z "$TARGET_DISK" ] || [ ! -b "$TARGET_DISK" ]; then
  echo "Usage: sudo $0 /dev/sdX (or /dev/nvme0n1)"
  echo "Installs AION ARM64 Live SquashFS onto target disk with UEFI ARM64 GRUB2."
  exit 1
fi
echo "Installing AION ARM64 OS onto $TARGET_DISK..."
parted -s "$TARGET_DISK" mklabel gpt
parted -s "$TARGET_DISK" mkpart ESP fat32 1MiB 513MiB
parted -s "$TARGET_DISK" set 1 esp on
parted -s "$TARGET_DISK" mkpart primary ext4 513MiB 100%

P1="${TARGET_DISK}1"; [ -b "${TARGET_DISK}p1" ] && P1="${TARGET_DISK}p1"
P2="${TARGET_DISK}2"; [ -b "${TARGET_DISK}p2" ] && P2="${TARGET_DISK}p2"
mkfs.vfat -F32 "$P1"
mkfs.ext4 -F "$P2"

MNT="/tmp/aion-arm64-install-mnt"
mkdir -p "$MNT"
mount "$P2" "$MNT"
mkdir -p "$MNT/boot/efi"
mount "$P1" "$MNT/boot/efi"

SQUASH="/run/live/medium/live/filesystem.squashfs"
[ -f "$SQUASH" ] || SQUASH="/cdrom/live/filesystem.squashfs"
unsquashfs -f -d "$MNT" "$SQUASH"

ROOT_UUID="$(blkid -s UUID -o value "$P2")"
EFI_UUID="$(blkid -s UUID -o value "$P1")"
cat <<FSTAB > "$MNT/etc/fstab"
UUID=$ROOT_UUID / ext4 errors=remount-ro 0 1
UUID=$EFI_UUID /boot/efi vfat umask=0077 0 1
FSTAB

for d in dev proc sys run; do mount --bind "/$d" "$MNT/$d"; done
chroot "$MNT" grub-install --target=arm64-efi --efi-directory=/boot/efi --bootloader-id=AION --removable --no-nvram || true
chroot "$MNT" update-grub
for d in run sys proc dev; do umount "$MNT/$d"; done
umount "$MNT/boot/efi"
umount "$MNT"
echo "AION ARM64 installation complete. Reboot and remove live media."
