#!/bin/sh
# Runs in an Alpine container: installs the same functions, reports sizes.
set -eu
# Alpine names differ; list which ones exist before installing.
apk add -q squashfs-tools
r=/sys2; mkdir -p $r/etc/apk; cp -r /etc/apk/repositories /etc/apk/keys $r/etc/apk/
apk add -q --root $r --initdb --no-scripts alpine-base openrc eudev dbus elogind seatd nftables dnsmasq ca-certificates networkmanager networkmanager-wifi wpa_supplicant wireless-regdb iproute2 cage mesa-dri-gallium mesa-egl mesa-gles xkeyboard-config python3 py3-gobject3 gtk4.0 webkit2gtk-6.0 glib-networking font-noto bubblewrap setpriv chrony kmod
cat /etc/alpine-release
echo "alpine packages: $(apk info --root $r 2>/dev/null | wc -l)"
echo "alpine unpacked MB: $(du -sm $r | cut -f1)"
mksquashfs $r /tmp/a.img -noappend -comp zstd -Xcompression-level 19 -b 256K -quiet -no-progress >/dev/null
echo "alpine system without drivers, packed MB: $(($(stat -c %s /tmp/a.img)/1000000))"
apk add -q --root $r --no-scripts linux-lts linux-firmware || true
echo "alpine with linux-lts and all firmware unpacked MB: $(du -sm $r | cut -f1)"
apk search shim | grep -iE '^shim|signed' || echo "alpine: no signed shim package found"
apk search -q grub | head -20
strings -v >/dev/null 2>&1 || true
ls -la $r/boot || true
