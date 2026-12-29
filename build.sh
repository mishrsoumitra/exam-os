#!/bin/bash
# Builds a live, locked-down Debian 13 exam image.
#   sudo ./build.sh          full build
#   sudo ./build.sh iso      repack only, after editing exam.conf
# It only writes inside ./build and ./out. It never writes to a disk device.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
build=${BUILD_DIR:-$here/build}
out=${OUT_DIR:-$here/out}
conf=${EXAM_CONF:-$here/exam.conf}

# Every package comes from this dated copy of the Debian archive. Move the date
# forward to pick up security updates, then rebuild and retest.
snapshot=${SNAPSHOT:-20261226T000000Z}
archive=https://snapshot.debian.org/archive
suite=trixie
label=EXAMOS

die() { echo "error: $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || die "run this with sudo"
[[ $(uname -m) == x86_64 ]] || die "build on an x86-64 machine"
for tool in mmdebstrap mksquashfs xorriso mformat mcopy sbverify cpio zstd xz modinfo depmod; do
  command -v "$tool" >/dev/null || die "missing $tool, see README.md for the packages to install"
done

s=$snapshot
SOURCE_DATE_EPOCH=$(date -u -d "${s:0:4}-${s:4:2}-${s:6:2} ${s:9:2}:${s:11:2}:${s:13:2}" +%s)
export SOURCE_DATE_EPOCH
mkdir -p "$build" "$out"
[[ -r $conf ]] || die "no settings file: copy exam.example.conf to exam.conf and edit it"

build_rootfs() {
  rm -rf "${build:?}/bootfiles"
  rm -rf --one-file-system "${build:?}/rootfs"
  rm -f "${build:?}/squashfs.img"
  mkdir -p "$build/bootfiles"
  local packages
  packages=$(grep -v '^#' "$here/packages.txt" | paste -sd,)
  # Exam apps: every .deb in the apps folder is installed with its dependencies.
  local deb app_hook=()
  for deb in "$here"/apps/*.deb; do
    [[ -e $deb ]] || continue
    packages+=,$deb
    app_hook=(--hook-dir=/usr/share/mmdebstrap/hooks/file-mirror-automount)
  done
  local keyring=/usr/share/keyrings/debian-archive-keyring.gpg
  # An old copy says that it is out of date. That is what we want here.
  local options='[check-valid-until=no]' parts='main non-free-firmware'
  mmdebstrap --mode=root --variant=apt --architectures=amd64 \
    --components=main,non-free-firmware --keyring="$keyring" \
    --include="$packages" "${app_hook[@]}" \
    --setup-hook="install -D -m 0644 '$here/newer-drivers.pref' \"\$1/etc/apt/preferences.d/exam.pref\"" \
    --dpkgopt='path-exclude=/usr/share/man/*' \
    --dpkgopt='path-exclude=/usr/share/doc/*' \
    --dpkgopt='path-include=/usr/share/doc/*/copyright' \
    --customize-hook="'$here/customize.sh' \"\$1\" '$here/overlay' '$build/bootfiles'" \
    "$suite" "$build/rootfs" \
    "deb $options $archive/debian/$snapshot $suite $parts" \
    "deb $options $archive/debian/$snapshot $suite-updates $parts" \
    "deb $options $archive/debian/$snapshot $suite-backports $parts" \
    "deb $options $archive/debian-security/$snapshot $suite-security $parts"
}

pack_rootfs() {
  # Same file times in every build. Older ones stay: Python checks them.
  find "$build/rootfs" -newermt "@$SOURCE_DATE_EPOCH" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
  # Files needed at every start go first, in the order of use. "first"
  # reads that part, "start-size" megabytes, in one go.
  local squash=(-noappend -comp zstd -Xcompression-level 19 -b 256K -quiet -no-progress)
  awk '{ gsub(/[ \\]/, "\\\\&"); print $0, 32767 - NR }' "$build/bootfiles/startup" > "$build/sort"
  mksquashfs "$build/rootfs" "$build/squashfs.img" "${squash[@]}" -sort "$build/sort"
  tar -C "$build/rootfs" -cf - -T "$build/bootfiles/startup" |
    mksquashfs - "$build/start.img" -tar "${squash[@]}"
  echo $(($(stat -c %s "$build/start.img") / 1048576 + 1)) > "$build/bootfiles/start-size"
  rm -rf --one-file-system "${build:?}/rootfs"
  rm "${build:?}/start.img" "${build:?}/sort"
}

build_iso() {
  local bootfiles=$build/bootfiles
  [[ -s $build/squashfs.img && -s $bootfiles/vmlinuz ]] || die "run a full build first"
  grep -q '^EXAM_URL=https\?://.' "$conf" || die "EXAM_URL in $conf must start with https:// or http://"

  # Find a missing app now, not in the exam hall.
  local app
  sed -nE 's/^(EXAM|PROCTOR)_APP=//p' "$conf" | while read -r app; do
    [[ -z $app || $app == browser ]] || grep -qxF -e "$app" "$bootfiles/apps" || die "$conf wants \"$app\", but the build had no apps/$app.launch"
  done

  # Refuse to pack boot files that would fail with Secure Boot on.
  local signed
  for signed in shimx64.efi grubx64.efi vmlinuz; do
    sbverify --list "$bootfiles/$signed" 2>/dev/null | grep 'issuer:' >/dev/null || die "$signed is not signed"
  done
  # Some new PCs trust only the 2023 certificate, and older ones only the 2011 one.
  local year
  for year in 2011 2023; do
    sbverify --list "$bootfiles/shimx64.efi" 2>/dev/null | grep "issuer:.*UEFI CA $year" >/dev/null || die "the boot loader lacks Microsoft's $year signature"
  done

  local iso=$build/iso
  rm -rf "${build:?}/iso"
  mkdir -p "$iso"/{.disk,boot/grub/i386-pc,LiveOS}
  # Debian's signed GRUB finds the boot medium by looking for this file.
  echo "Debian 13 based exam image, packages from $snapshot" > "$iso/.disk/info"
  cp "$here/grub.cfg" "$iso/boot/grub/grub.cfg"
  cp "$bootfiles/vmlinuz" "$bootfiles/initrd.img" "$iso/boot/"
  cp "$bootfiles/eltorito.img" "$iso/boot/grub/i386-pc/"
  ln "$build/squashfs.img" "$iso/LiveOS/squashfs.img" 2>/dev/null || cp "$build/squashfs.img" "$iso/LiveOS/"
  cp "$bootfiles/start-size" "$iso/LiveOS/"
  install -m 0644 "$conf" "$iso/exam.conf"

  local esp=$build/esp.img
  truncate -s 0 "$esp" && truncate -s 8M "$esp"
  mformat -i "$esp" -N 45584d31 -v EXAMESP ::
  mmd -i "$esp" ::/EFI ::/EFI/BOOT
  touch -d "@$SOURCE_DATE_EPOCH" "$bootfiles"/*.efi
  mcopy -m -i "$esp" "$bootfiles/shimx64.efi" ::/EFI/BOOT/BOOTX64.EFI
  mcopy -m -i "$esp" "$bootfiles/grubx64.efi" "$bootfiles/mmx64.efi" ::/EFI/BOOT/

  # Fedora's boot loader reads its settings from its own small partition.
  [[ ! -e $bootfiles/esp-grub.cfg ]] || mcopy -m -i "$esp" "$bootfiles/esp-grub.cfg" ::/EFI/BOOT/grub.cfg

  find "$iso" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
  xorriso -as mkisofs -quiet -r -V "$label" -o "$out/exam-os.iso" \
    --grub2-mbr "$bootfiles/boot_hybrid.img" --mbr-force-bootable -partition_offset 16 \
    -append_partition 2 0xef "$esp" -appended_part_as_gpt \
    -c /boot/boot.cat \
    -b /boot/grub/i386-pc/eltorito.img -no-emul-boot -boot-load-size 4 -boot-info-table --grub2-boot-info \
    -eltorito-alt-boot -e --interval:appended_partition_2:all:: -no-emul-boot \
    "$iso"
  cp "$bootfiles/packages.manifest" "$out/exam-os.manifest"
  (cd "$out" && sha256sum exam-os.iso > exam-os.iso.sha256)
  ls -lh "$out"
}

case ${1:-all} in
  all) build_rootfs; "$here/trim.py" "$build/rootfs" "$build/bootfiles/startup"; pack_rootfs; build_iso ;;
  iso) build_iso ;;
  *) die "usage: sudo ./build.sh [all|iso]" ;;
esac
