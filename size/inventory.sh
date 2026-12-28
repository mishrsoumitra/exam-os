#!/bin/bash
# inventory.sh ROOT: what fills the system image, compressed as in the real one
set -uo pipefail
root=$1
sq() { # name, paths relative to root...
  local name=$1; shift; local list=(); for p; do [[ -e $root/$p ]] && list+=("$p"); done
  ((${#list[@]})) || return
  (cd "$root" && tar -cf - "${list[@]}") | mksquashfs - /tmp/g.img -tar -noappend -comp zstd -Xcompression-level 19 -b 256K -quiet -no-progress >/dev/null
  printf 'GROUP %8.1f MB packed %8.1f MB raw  %s\n' "$(stat -c %s /tmp/g.img | awk '{print $1/1e6}')" "$(cd "$root" && du -scb --apparent-size "${list[@]}" | tail -1 | awk '{print $1/1e6}')" "$name"
}
k=$(basename "$root"/usr/lib/modules/*); m=usr/lib/modules/$k
sq all-firmware usr/lib/firmware; sq all-modules "$m"
sq all-usr-lib-x86 usr/lib/x86_64-linux-gnu; sq usr-bin usr/bin; sq usr-sbin usr/sbin; sq usr-share usr/share; sq python usr/lib/python3 usr/lib/python3.13; sq systemd usr/lib/systemd usr/lib/udev; sq var var; sq etc etc
for d in "$root/$m"/kernel/*/ ; do sq "mod $(basename "$d")" "$m/kernel/$(basename "$d")"; done
for d in "$root/$m"/kernel/drivers/*/ "$root/$m"/kernel/drivers/net/*/ ; do sq "mod ${d#"$root/$m/kernel/"}" "${d#"$root/"}"; done
for d in "$root"/usr/lib/firmware/*/ ; do [ "$(du -s "$d" | cut -f1)" -gt 1500 ] && sq "fw $(basename "$d")" "${d#"$root/"}"; done
for d in "$root"/usr/share/*/ ; do [ "$(du -s "$d" | cut -f1)" -gt 1500 ] && sq "share $(basename "$d")" "${d#"$root/"}"; done
echo PACKAGES; chroot "$root" dpkg-query -W -f='${Installed-Size}\t${Package}\n' | sort -rn | head -90
echo FILELIST; (cd "$root" && find . -xdev \( -type f -o -type l \) -printf '%s\t%p\t%l\n') | xz -9 | base64 -w 200
echo MODFW; find "$root/$m" -name '*.ko*' -print0 | xargs -0 -n 40 modinfo -F firmware >/dev/null 2>&1
find "$root/$m" -name '*.ko*' | while read -r f; do modinfo "$f" 2>/dev/null | awk -v f="${f#"$root/$m/"}" '/^firmware:/{print f"\t"$2}'; done | xz -9 | base64 -w 200
echo ENDALL
