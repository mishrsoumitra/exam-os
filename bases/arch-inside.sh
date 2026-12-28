#!/bin/bash
# Runs in an Arch container: programs from a dated copy of Arch into /w/root.
set -euxo pipefail
date=${ARCH_DATE:-2026/12/26}
echo "Server = https://archive.archlinux.org/repos/$date/\$repo/os/\$arch" > /etc/pacman.d/mirrorlist
pacman-key --init >/dev/null 2>&1; pacman-key --populate archlinux >/dev/null 2>&1
# The container may be newer or older than the dated copy; the keys must match it.
pacman -Syy --noconfirm archlinux-keyring >/dev/null
mkdir -p /tmp/pkg /w/root/{var/lib/pacman,proc,dev,sys}
mount -t proc proc /w/root/proc; mount --bind /dev /w/root/dev
mapfile -t list < <(grep -v '^#' /src/bases/arch.txt)
pacman -r /w/root --cachedir /tmp/pkg -Sy --noconfirm --disable-sandbox "${list[@]}" > /w/pacman.log 2>&1 || { tail -40 /w/pacman.log; exit 1; }
grep -iE 'error|warning' /w/pacman.log | head -20 || true
pacman -r /w/root -Qi | awk -F' : ' '/^Name/{n=$2}/^Version/{v=$2}/^Installed Size/{print $2"\t"n"\t"v}' > /w/boot/packages.manifest
umount /w/root/proc /w/root/dev
rm -rf /w/root/var/lib/pacman/sync
