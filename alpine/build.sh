#!/bin/bash
# alpine/build.sh DEBIAN_BUILD NEW_BUILD: see README.md here. Needs docker and root.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
debian=$(realpath "$1") build=$2
release=${ALPINE_RELEASE:-v3.25}
compression=${COMPRESSION:--comp zstd -Xcompression-level 19 -b 256K}
export SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-1798243200}
mkdir -p "$build"
build=$(realpath "$build") root=$build/rootfs
rm -rf --one-file-system "${root:?}"
mkdir -p "$root"
cp -r "$debian/bootfiles" "$build/"

mapfile -t packages < <(grep -v '^#' "$here/packages.txt")
docker run --rm -v "$root:/new" "alpine:${release#v}" sh -euc '
  for repo in main community; do echo "https://dl-cdn.alpinelinux.org/alpine/$0/$repo"; done > /tmp/repos
  mkdir -p /new/etc/apk; cp -r /etc/apk/keys /new/etc/apk/; cp /tmp/repos /new/etc/apk/repositories
  apk add -q --root /new --initdb --no-cache "$@"' "$release" "${packages[@]}"
chroot "$root" apk info --no-network -v 2>/dev/null | sort > "$build/bootfiles/packages.manifest"

# Drivers, firmware and fonts are the Debian image's own, bit for bit.
[[ -L $root/lib ]] || { echo "note: /lib and /usr/lib are separate here"; }
lib=$(realpath "$root/lib")
rm -rf "$lib/modules" "$lib/firmware"
cp -a "$debian/rootfs/usr/lib/modules" "$debian/rootfs/usr/lib/firmware" "$lib/"
[[ $lib == "$root/usr/lib" ]] || { ln -s ../../lib/modules "$root/usr/lib/modules"; ln -s ../../lib/firmware "$root/usr/lib/firmware"; }
for file in regulatory.db regulatory.db.p7s; do
  rm -f "$lib/firmware/$file"
  cp "$debian/rootfs/usr/lib/firmware/$file-debian" "$lib/firmware/$file" 2>/dev/null ||
    cp "$debian/rootfs/usr/lib/firmware/$file" "$lib/firmware/$file"
done
mkdir -p "$root/usr/share/fonts"
rm -rf "$root/usr/share/fonts/truetype"
cp -a "$debian/rootfs/usr/share/fonts/truetype" "$root/usr/share/fonts/"

# Our own files. Those for systemd are of no use here.
cp -r --no-preserve=ownership "$here/../overlay/." "$root/"
rm -rf "$root/etc/systemd" "$root/usr/lib/tmpfiles.d" "$root/etc/pam.d/exam-kiosk"
cp -r --no-preserve=ownership "$here/overlay/." "$root/"
ours=$root/usr/lib/exam-kiosk
chmod 0755 "$ours"/* "$root/etc/acpi/PWRF/00000080"
mkdir -p "$ours/apps"; : > "$build/bootfiles/apps"
change() { # FILE OLD NEW: a plain text replacement that must match
  python3 - "$ours/$1" "$2" "$3" << 'PY'
import pathlib, sys
path, old, new = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
text = path.read_text()
assert old in text, f"{path}: no {old!r}"
path.write_text(text.replace(old, new))
PY
}
# exam-dns asks the network's name servers itself and refuses every other name.
change apply-config 'server=/debian.pool.ntp.org/127.0.0.53' 'server=/pool.ntp.org/#'
change apply-config '/127.0.0.53\n' '/#\n'
change apply-config 'bind-interfaces no-resolv no-hosts' 'bind-interfaces resolv-file=/run/NetworkManager/resolv.conf address=/#/ no-hosts'
change start-session 'systemd-detect-virt --vm --quiet' '$here/is-virtual'
change kiosk '/run/systemd/resolve/resolv.conf' '/run/NetworkManager/resolv.conf'
change kiosk 'EARLY = "/run/exam-early"' 'EARLY = "/run/exam-session/early"'
# Without systemd, the early browser opens its own socket, before it loads.
change kiosk '            early.connect(path)
' '            for _ in range(100):
                if os.path.exists(path):
                    break
                time.sleep(0.02)
            early.connect(path)
'
change kiosk 'import socket
import sys

' 'import socket
import sys
import time

'
change kiosk 'import contextlib  # noqa: E402
' 'if "--early" in sys.argv:
    early_listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    early_listener.bind(EARLY + ".new")
    early_listener.listen(1)
    os.rename(EARLY + ".new", EARLY)

import contextlib  # noqa: E402
'
change kiosk 'with socket.socket(fileno=3) as listener:' 'with early_listener as listener:'
# Programs are in four folders here.
change first 'PATH=/usr/sbin:/usr/bin' 'PATH=/usr/sbin:/usr/bin:/sbin:/bin'
# Devices belong to groups here, not to whoever sits at the screen.
change hardware-check 'extra_groups=[]' 'extra_groups=os.getgrouplist("exam", EXAM_USER)'

echo exam > "$root/etc/hostname"
printf '127.0.0.1 localhost exam\n::1 localhost\n' > "$root/etc/hosts"
rm -f "$root/etc/resolv.conf"; echo 'nameserver 127.0.0.1' > "$root/etc/resolv.conf"
ln -sf /bin/busybox "$root/sbin/init"
mkdir -p "$root"/{dev,proc,sys,run,tmp,home}; chmod 1777 "$root/tmp"
in_new() { chroot "$root" /usr/bin/env SOURCE_DATE_EPOCH="$SOURCE_DATE_EPOCH" PATH=/usr/sbin:/usr/bin:/sbin:/bin "$@"; }
for group in seat render video audio; do in_new addgroup -S "$group" 2>/dev/null || true; done
in_new adduser -D -u 1000 -s /sbin/nologin exam
for group in seat render video audio; do in_new addgroup exam "$group"; done
in_new passwd -l root > /dev/null 2>&1 || true
in_new glib-compile-schemas /usr/share/glib-2.0/schemas
# The device manager's table of touchpad and keyboard corrections: Alpine's has
# been found missing, so use the one from the Debian image.
ls -l "$root"/etc/udev/hwdb.bin "$root"/usr/lib/udev/hwdb* 2>/dev/null | head -5 || true
rm -rf "$root/etc/udev/hwdb.bin" "$root/usr/lib/udev/hwdb.d"
mkdir -p "$root/usr/lib/udev"
cp "$debian/rootfs/usr/lib/udev/hwdb.bin" "$root/etc/udev/hwdb.bin"
echo "touchpad table: $(in_new udevadm hwdb --test='evdev:name:SynPS/2 Synaptics TouchPad:dmi:bvnLENOVO:bvr:bd:svnLENOVO:pn:pvrThinkPadT440s:' | tr '\n' ' ')"
in_new fc-cache -s
in_new depmod -a "$(basename "$lib"/modules/*)"
# Nothing needs more rights than it was started with.
find "$root" -xdev -perm /6000 -type f -print -exec chmod ug-s {} +

if [[ ${LEAN:-} == yes ]]; then "$here/lean.py" "$root" "$debian/rootfs"; fi

# The same lists as customize.sh makes: files every start needs, in order of use.
# Without libLLVM (189 MB): every start opens it here, but uses little of it.
mount --bind /dev "$root/dev"
trap 'umount "$root/dev" 2>/dev/null || true' EXIT
in_new /bin/bash -euo pipefail << 'EOF'
shopt -s nullglob
with_libraries() {
  local file
  for file; do
    [[ -e $file ]] || { echo "startup list: no $file" >&2; continue; }
    { ldd "$file" 2>/dev/null || true; } | grep -o '/[^ ]*' || true
    echo "$file"
  done
}
tidy() {
  while read -r file; do
    [[ ! -f $file ]] || readlink -f "$file"
  done | grep -vE 'libicudata|libLLVM' | sed 's,^/,,' | awk '!seen[$0]++'
}
{
  with_libraries /usr/bin/cage "$(readlink -f /usr/bin/python3)" /usr/lib/python3*/site-packages/gi/_gi.*.so
  with_libraries /usr/lib/libgtk-4.so.1
  printf '%s\n' /usr/lib/girepository-1.0/*.typelib
  with_libraries /usr/lib/libwebkitgtk-6.0.so.4 /usr/libexec/webkitgtk-6.0/WebKit{Network,Web}Process /usr/bin/bwrap
  find /usr/lib/webkitgtk-6.0 /usr/lib/gio/modules -name '*.so'
} | tidy > /usr/lib/exam-kiosk/preload
{
  with_libraries /bin/{bash,kmod,busybox,coreutils}
  printf '%s\n' /lib/modules/*/modules.*.bin /lib/modules/*/kernel/{fs/autofs/autofs4,net/netfilter/nf_tables}.ko*
  for name in udevd udevadm setpriv setsid nft dnsmasq dbus-daemon seatd NetworkManager wpa_supplicant ip; do
    with_libraries "$(command -v "$name")"
  done
  find /usr/lib/NetworkManager -name '*.so'
  find /etc /lib/udev/rules.d /usr/lib/udev/rules.d /usr/lib/exam-kiosk -type f ! -path '/etc/apk/*' 2>/dev/null || true
  sed 's,^,/,' /usr/lib/exam-kiosk/preload
  find /usr/lib/python3*/site-packages/gi -name '*.pyc'
  printf '%s\n' /usr/share/fonts/truetype/noto/NotoSans-{Regular,Bold}.ttf /usr/share/glib-2.0/schemas/gschemas.compiled
} | tidy > /tmp/startup
EOF
umount "$root/dev"
mv "$root/tmp/startup" "$build/bootfiles/startup"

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
