#!/bin/bash
# pack.sh NAME COMPRESSOR BLOCK OPTION...: trims the unpacked system and packs it
set -euo pipefail
name=$1 comp=$2 block=$3; shift 3
b=$PWD/build; export SOURCE_DATE_EPOCH=1798243200
(($# == 0)) || python3 size/trim.py "$b/rootfs" "$@"
case $comp in
  zstd19) squash=(-comp zstd -Xcompression-level 19) ;;
  zstd22) squash=(-comp zstd -Xcompression-level 22) ;;
  xz) squash=(-comp xz -Xbcj x86) ;;
esac
squash+=(-noappend -b "$block" -quiet -no-progress)
while read -r f; do for g in "$f" "${f%.xz}"; do [[ -e $b/rootfs/$g ]] && { echo "$g"; break; }; done; done < "$b/bootfiles/startup" > "$b/startup" || true
echo "startup files: $(wc -l < "$b/bootfiles/startup") before, $(wc -l < "$b/startup") now"
awk '{ gsub(/[ \\]/, "\\\\&"); print $0, 32767 - NR }' "$b/startup" > "$b/sort"
find "$b/rootfs" -newermt "@$SOURCE_DATE_EPOCH" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
mksquashfs "$b/rootfs" "$b/squashfs.img" "${squash[@]}" -sort "$b/sort"
tar -C "$b/rootfs" -cf - -T "$b/startup" | mksquashfs - "$b/start.img" -tar "${squash[@]}"
echo $(($(stat -c %s "$b/start.img") / 1048576 + 1)) > "$b/bootfiles/start-size"
BUILD_DIR=$b OUT_DIR=$PWD/out EXAM_CONF=$PWD/test/exam.conf ./build.sh iso > /dev/null
mv out/exam-os.iso "$name.iso"
BUILD_DIR=$b OUT_DIR=$PWD/out EXAM_CONF=$PWD/test/hardware.conf ./build.sh iso > /dev/null
echo "RESULT $name $(stat -c %s "$name.iso") bytes, start part $(cat "$b/bootfiles/start-size") MB"
