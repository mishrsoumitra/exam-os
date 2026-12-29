#!/bin/bash
# inventory.sh ROOT: what fills the system, compressed as in the image, in bytes
set -euo pipefail
cd "$1"
packed() {
  local name=$1; shift
  tar -cf - "$@" | tee >(wc -c > /tmp/raw) |
    mksquashfs - /tmp/part.img -tar -noappend -comp zstd -Xcompression-level 19 -b 256K -quiet -no-progress > /dev/null
  sleep 1
  printf 'GROUP %11d packed %11d raw  %s\n' "$(stat -c %s /tmp/part.img)" "$(cat /tmp/raw)" "$name"
}
packed firmware usr/lib/firmware
packed modules usr/lib/modules
packed fonts usr/share/fonts
packed programs --exclude=./usr/lib/firmware --exclude=./usr/lib/modules --exclude=./usr/share/fonts --exclude=./dev --exclude=./proc --exclude=./sys --exclude=./run .
echo BIGGEST; find . -xdev -type f ! -path './usr/lib/firmware/*' ! -path './usr/lib/modules/*' -printf '%s %p\n' | sort -rn | sed -n 1,30p
echo FOLDERS; du -x --apparent-size -k -d 4 --exclude=firmware --exclude=modules . | sort -rn | sed -n 1,90p
