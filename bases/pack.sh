#!/bin/bash
# pack.sh ROOT BOOTDIR NAME COMPRESSOR BLOCK: NAME.iso and NAME-hw.iso
set -euo pipefail
root=${1:?} boot=${2:?} name=${3:?} comp=${4:?} block=${5:?}
export SOURCE_DATE_EPOCH=1798243200
b=$PWD/pack-$name; mkdir "$b"; cp -r "$boot" "$b/bootfiles"
case $comp in zstd19) squash=(-comp zstd -Xcompression-level 19) ;; zstd22) squash=(-comp zstd -Xcompression-level 22) ;; xz) squash=(-comp xz -Xbcj x86) ;; esac
squash+=(-noappend -b "$block" -quiet -no-progress)
while read -r f; do for g in "$f" "${f%.xz}"; do [[ -e $root/$g ]] && { echo "$g"; break; }; done; done < "$boot/startup" > "$b/startup" || true
awk '{ gsub(/[ \\]/, "\\\\&"); print $0, 32767 - NR }' "$b/startup" > "$b/sort"
find "$root" -newermt "@$SOURCE_DATE_EPOCH" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
mksquashfs "$root" "$b/squashfs.img" "${squash[@]}" -sort "$b/sort"
tar -C "$root" -cf - -T "$b/startup" | mksquashfs - "$b/start.img" -tar "${squash[@]}"
echo $(($(stat -c %s "$b/start.img") / 1048576 + 1)) > "$b/bootfiles/start-size"
for kind in exam hardware; do
  BUILD_DIR=$b OUT_DIR=$b/out EXAM_CONF=$PWD/test/$kind.conf ./build.sh iso > /dev/null
  suffix=; [[ $kind == exam ]] || suffix=-hw
  mv "$b/out/exam-os.iso" "$name$suffix.iso"
done
echo "RESULT $name $(stat -c %s "$name.iso") bytes, start part $(cat "$b/bootfiles/start-size") MB, initrd $(stat -c %s "$boot/initrd.img"), kernel $(stat -c %s "$boot/vmlinuz")"
if [[ $comp == zstd19 ]]; then
  for part in usr/lib/firmware usr/lib/modules; do
    mksquashfs "$root/$part" "$b/p.img" "${squash[@]}" >/dev/null; echo "PART $name $part $(stat -c %s "$b/p.img")"
  done
fi
