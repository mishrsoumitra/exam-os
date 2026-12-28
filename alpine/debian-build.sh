#!/bin/bash
# alpine/debian-build.sh DEBIAN_BUILD NEW_BUILD: packs the Debian system the same way, to compare
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd) debian=$1 build=$2
compression=${COMPRESSION:?}
export SOURCE_DATE_EPOCH=1798243200
mkdir -p "$build"; mv "$debian/rootfs" "$debian/bootfiles" "$build/"
root=$(realpath "$build/rootfs")
# shellcheck disable=SC2086
if [[ -n ${TRIM:-} ]]; then "$here/trim.py" "$root" $TRIM; fi
find "$root" -newermt "@$SOURCE_DATE_EPOCH" -exec touch -h -d "@$SOURCE_DATE_EPOCH" {} +
squash=(-noappend -quiet -no-progress $compression)
while read -r file; do for name in "$file" "${file%.xz}"; do [[ -e $root/$name ]] && { echo "$name"; break; }; done; done < "$build/bootfiles/startup" > "$build/startup" || true
awk '{ gsub(/[ \\]/, "\\\\&"); print $0, 32767 - NR }' "$build/startup" > "$build/sort"
rm -f "$build/squashfs.img" "$build/start.img"
mksquashfs "$root" "$build/squashfs.img" "${squash[@]}" -sort "$build/sort"
tar -C "$root" -cf - -T "$build/startup" | mksquashfs - "$build/start.img" -tar "${squash[@]}"
echo $(($(stat -c %s "$build/start.img") / 1048576 + 1)) > "$build/bootfiles/start-size"
rm "$build/start.img" "$build/sort"
echo "system image $(stat -c %s "$build/squashfs.img") bytes, start part $(< "$build/bootfiles/start-size") MB"
