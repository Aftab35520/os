#!/usr/bin/env bash
set -euo pipefail

BUILD_DIR="${AION_MINT_BUILD:-/opt/aion-mint-build}"
ISO_DIR="$BUILD_DIR/iso"
ROOTFS="$BUILD_DIR/rootfs"
OUT_ISO="${1:-/opt/aion/dist/aion-mint-os-0.5.0-amd64.iso}"
TMP_ISO="/tmp/aion-mint-os-0.5.0-amd64.iso"

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with sudo: sudo $0 [output.iso]"
  exit 1
fi

for m in "$ROOTFS/dev/pts" "$ROOTFS/dev" "$ROOTFS/proc" "$ROOTFS/sys" "$ROOTFS/run"; do
  mountpoint -q "$m" && umount -lf "$m" || true
done

chmod -R u+w "$ISO_DIR"
mkdir -p "$(dirname "$OUT_ISO")"

echo "[1/5] Updating kernel, initrd (AION Plymouth splash), and boot branding..."
KVER_VMLINUZ=$(ls -1 "$ROOTFS"/boot/vmlinuz-* | sort -V | tail -n1)
KVER_INITRD=$(ls -1 "$ROOTFS"/boot/initrd.img-* | sort -V | tail -n1)
cp -f "$KVER_VMLINUZ" "$ISO_DIR/casper/vmlinuz"
cp -f "$KVER_INITRD" "$ISO_DIR/casper/initrd.lz"

echo 'AION OS 1.0 "Mint Edition" - Release amd64' > "$ISO_DIR/.disk/info"

sed -i \
  -e 's/Linux Mint 22.3 Cinnamon 64-bit/AION OS 1.0 (Mint Edition)/g' \
  -e 's/hostname=mint/hostname=aion-os/g' \
  -e 's/quiet splash --/console=ttyS0,115200n8 console=tty0 quiet splash --/g' \
  "$ISO_DIR/boot/grub/grub.cfg"

sed -i \
  -e 's/Welcome to Linux Mint 22.3 64-bit/Welcome to AION OS 1.0 (Mint Edition)/g' \
  -e 's/Start Linux Mint/Start AION OS 1.0/g' \
  -e 's/hostname=mint/hostname=aion-os/g' \
  -e 's/quiet splash --/console=ttyS0,115200n8 console=tty0 quiet splash --/g' \
  "$ISO_DIR/isolinux/live.cfg"

echo "[2/5] Writing package manifest and filesystem size..."
chroot "$ROOTFS" dpkg-query -W --showformat='${Package} ${Version}\n' > "$ISO_DIR/casper/filesystem.manifest"
du -sx --block-size=1 "$ROOTFS" | cut -f1 > "$ISO_DIR/casper/filesystem.size"

echo "[3/5] Cleaning transient runtime data & repacking compressed SquashFS..."
rm -rf "$ROOTFS/opt/aion/data/aion.db"* "$ROOTFS/opt/aion/data/ai_memory" "$ROOTFS/opt/aion/data/settings.json" "$ROOTFS/opt/aion/logs/"*
chmod 1777 "$ROOTFS/opt/aion/data" "$ROOTFS/opt/aion/logs" "$ROOTFS/opt/aion/run"
rm -f "$ISO_DIR/casper/filesystem.squashfs"
mksquashfs "$ROOTFS" "$ISO_DIR/casper/filesystem.squashfs" -comp zstd -Xcompression-level 6 -noappend

echo "[4/5] Regenerating MD5 checksums..."
(cd "$ISO_DIR" && rm -f md5sum.txt && find . -type f ! -path './isolinux/boot.cat' ! -path './isolinux/isolinux.bin' -print0 | xargs -0 md5sum > md5sum.txt)

echo "[5/5] Building hybrid UEFI + BIOS bootable ISO at $OUT_ISO..."
ISOHDPFX=""
for cand in /usr/lib/ISOLINUX/isohdpfx.bin "$ROOTFS/usr/lib/ISOLINUX/isohdpfx.bin"; do
  [ -f "$cand" ] && ISOHDPFX="$cand" && break
done
if [ -z "$ISOHDPFX" ]; then
  dd if="$BUILD_DIR/upstream/linuxmint-22.3-cinnamon-64bit.iso" of=/tmp/aion-isohdpfx.bin bs=432 count=1 status=none
  ISOHDPFX=/tmp/aion-isohdpfx.bin
fi

rm -f "$TMP_ISO"
xorriso -as mkisofs \
  -R -r -J -joliet-long -l -cache-inodes -iso-level 3 \
  -isohybrid-mbr "$ISOHDPFX" \
  -partition_offset 16 \
  -A "AION OS Live" \
  -publisher "AION OS Project" \
  -V "AION_OS_1_0" \
  -b isolinux/isolinux.bin -c isolinux/boot.cat \
  -no-emul-boot -boot-load-size 4 -boot-info-table \
  -eltorito-alt-boot -e boot/grub/efi.img -no-emul-boot \
  -isohybrid-gpt-basdat -isohybrid-apm-hfsplus \
  -o "$TMP_ISO" "$ISO_DIR"

test -s "$TMP_ISO"
mv -f "$TMP_ISO" "$OUT_ISO"
sha256sum "$OUT_ISO" > "${OUT_ISO}.sha256"
ls -lh "$OUT_ISO"
cat "${OUT_ISO}.sha256"
