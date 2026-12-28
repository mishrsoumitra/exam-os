#!/bin/bash
# early/build.sh ROOT BUSYBOX OUTPUT
# Builds the RAM disk that starts first: early/init, busybox and a few drivers.
set -euo pipefail
root=${1:?} busybox=${2:?} output=${3:?}
here=$(cd "$(dirname "$0")" && pwd)
version=$(basename "$(echo "$root"/usr/lib/modules/*)")
source=$root/usr/lib/modules/$version
work=$(mktemp -d -p "$root/tmp")
trap 'rm -rf "${work:?}"' EXIT
target=$work/lib/modules/$version

install -d "$work"/{bin,dev,proc,sys,run,new} "$target"
install -m 0755 "$here/init" "$work/init"
install -m 0755 "$busybox" "$work/bin/busybox"
for tool in sh mount umount mkdir modprobe find cat grep sort xargs dd sleep losetup switch_root reboot; do
  "$busybox" --list | grep -x "$tool" > /dev/null || { echo "busybox has no $tool" >&2; exit 1; }
  ln -s busybox "$work/bin/$tool"
done

# The listed drivers, then whatever modules.dep says they need.
while read -r path; do
  [[ -z $path || $path == \#* ]] && continue
  # A path is a folder, or one driver without its .xz ending.
  [[ -d $source/kernel/$path ]] || path=$path.xz
  found=$(cd "$source" && find "kernel/$path" -name '*.ko.xz' 2> /dev/null || true)
  # Fedora has some of these inside the kernel itself.
  if [[ -z $found ]] && grep -q "^kernel/${path%.xz}" "$source/modules.builtin"; then continue; fi
  [[ -n $found ]] || { echo "early/drivers.txt: no driver at $path" >&2; exit 1; }
  while read -r module; do
    grep "^$module:" "$source/modules.dep" | tr -d ':' | tr ' ' '\n'
  done <<< "$found"
done < "$here/drivers.txt" | sort -u | while read -r module; do
  [[ -n $module ]] || continue
  install -d "$target/$(dirname "$module")"
  # Unpacked, because busybox cannot read .xz. The signatures stay valid.
  xz -dc "$source/$module" > "$target/${module%.xz}"
done
cp "$source"/modules.{order,builtin,builtin.modinfo} "$target/"
chroot "$root" depmod -b "/tmp/$(basename "$work")" "$version"

find "$work" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
(cd "$work" && find . -print0 | LC_ALL=C sort -z |
  cpio --null --create --format=newc --owner=0:0 --reproducible --quiet) | zstd -q -19 -T1 > "$output"
