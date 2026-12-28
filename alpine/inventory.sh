#!/bin/bash
# alpine/inventory.sh ROOT...: what fills a system, packed as in the real image
squash=(-noappend -comp zstd -Xcompression-level 19 -b 256K -quiet -no-progress)
size() { # NAME, then paths from standard input
  tar -C "$root" --no-recursion -cf - -T - | mksquashfs - "/tmp/part.$$" -tar "${squash[@]}" > /dev/null
  printf 'GROUP %-28s %-10s %8.1f MB\n' "$root" "$1" "$(($(stat -c %s "/tmp/part.$$") / 100000))e-1"
}
for root; do
  list=$(cd "$root" && find . -xdev -mindepth 1 | sed 's,^\./,,')
  size firmware < <(grep -E '^(usr/)?lib/firmware' <<< "$list")
  size modules < <(grep -E '^(usr/)?lib/modules' <<< "$list")
  size fonts < <(grep -E '^usr/share/fonts' <<< "$list")
  size locale < <(grep -E '^usr/share/(locale|i18n)' <<< "$list")
  size share-rest < <(grep -E '^usr/share/' <<< "$list" | grep -vE '^usr/share/(locale|i18n|fonts)')
  size others < <(grep -vE '^(usr/)?lib/(firmware|modules)|^usr/share/' <<< "$list")
  echo "LARGEST in $root"
  (cd "$root" && find . -xdev -type f ! -path '*/firmware/*' ! -path '*/lib/modules/*' ! -path '*/fonts/*' -printf '%s %p\n') | sort -rn | head -70
done
