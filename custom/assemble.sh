#!/bin/bash
# assemble.sh PROGRAMS DEBIAN BUILD
# Puts the exam system together in BUILD/rootfs and BUILD/bootfiles:
#   PROGRAMS  folder with rootfs.tar and getent, from programs.yml, and
#             repairs.tar, from repairs.yml
#   DEBIAN    folder with the rootfs and bootfiles of the Debian image. Only its
#             drivers, firmware, fonts, sound profiles and signed boot files are used.
set -euo pipefail
programs=${1:?} debian=${2:?}/rootfs signed=${2:?}/bootfiles build=${3:?}
here=$(cd "$(dirname "$0")" && pwd)
overlay=$here/../overlay
root=$build/rootfs bootdir=$build/bootfiles
[[ $EUID -eq 0 ]] || { echo "run this with sudo" >&2; exit 1; }

mkdir -p "$root" "$bootdir"
tar -C "$root" -xf "$programs/rootfs.tar"
# Mesa and dnsmasq as repairs.yml built them again.
rm -f "$root"/usr/lib/libgallium*
tar -C "$root" --no-same-owner --exclude=./usr/lib/pkgconfig -xf "$programs/repairs.tar"
install -m 0755 "$programs/getent" "$root/usr/bin/getent"

# Tools for developers, and data that nothing here reads.
(cd "$root/usr" && rm -rf bin/gtk4-* bin/sqlite3 bin/g-ir-* bin/vala* bin/*-config bin/openssl lib/libgfortran.* lib/gobject-introspection \
  lib/python3*/{ensurepip,turtledemo,idlelib,unittest,_pyrepl,pydoc_data,config-*,tkinter,lib2to3} libexec/libinput libexec/installed-tests \
  share/{vala,bash-completion,gtk-4.0/emoji,gobject-introspection-1.0,gettext,aclocal,gdb,locale} share/zoneinfo/{right,posix} \
  share/hwdata/{pci,usb}.ids lib/spa-0.2/{videotestsrc,audiotestsrc,test} etc/pkcs11)

# From Debian: signed drivers with their firmware, fonts and sound profiles.
mkdir -p "$root"/usr/lib/{modules,firmware} "$root"/usr/share/{fonts/truetype,alsa}
cp -a "$debian"/usr/lib/modules/. "$root/usr/lib/modules/"
cp -a "$debian"/usr/lib/firmware/. "$root/usr/lib/firmware/"
cp -a "$debian/usr/share/fonts/truetype/noto" "$root/usr/share/fonts/truetype/"
rm -rf "${root:?}/usr/share/alsa/ucm2"
cp -a "$debian/usr/share/alsa/ucm2" "$root/usr/share/alsa/"
mkdir -p "$root/usr/lib/locale"
cp -a "$debian/usr/lib/locale/C.utf8" "$root/usr/lib/locale/"
# These two are links into a folder that only Debian has.
for file in regulatory.db regulatory.db.p7s; do
  rm -f "${root:?}/usr/lib/firmware/$file"
  cp "$debian/usr/lib/firmware/$file-upstream" "$root/usr/lib/firmware/$file"
done
cp -a "$signed"/. "$bootdir/"

# The fonts of the languages used in India, Arabic, mathematics and symbols.
find "$root/usr/share/fonts/truetype/noto" -type f | grep -vE '/Noto((Sans|Serif)-(Regular|Bold|Italic|BoldItalic)|SansMono-(Regular|Bold)|Sans(Devanagari|Bengali|Tamil|Telugu|Kannada|Malayalam|Gujarati|Gurmukhi|Oriya|Arabic|Math|Symbols|Symbols2)-(Regular|Bold))\.ttf$' |
  tr '\n' '\0' | xargs -0 rm -f

cp -r --no-preserve=ownership "$overlay/." "$root/"
cp -r --no-preserve=ownership "$here/overlay/." "$root/"
install -d "$root/usr/lib/exam-kiosk/apps"
: > "$bootdir/apps"
echo exam > "$root/etc/hostname"
printf '127.0.0.1 localhost exam\n::1 localhost\n' > "$root/etc/hosts"

# The browser account: no password and no login shell.
echo 'exam:x:1000:1000::/home/exam:/usr/sbin/nologin' >> "$root/etc/passwd"
echo 'exam:!:20000::::::' >> "$root/etc/shadow"
echo 'exam:x:1000:' >> "$root/etc/group"
install -d -o 1000 -g 1000 -m 0700 "$root/home/exam"
[[ -e $root/usr/sbin/nologin ]] || ln -s ../bin/false "$root/usr/sbin/nologin"
# Buildroot leaves only the compiled settings in the system, so compile them again
# with ours added.
cp "$root"/usr/share/glib-2.0/schemas/*.override "$programs/schemas/"
glib-compile-schemas --targetdir="$root/usr/share/glib-2.0/schemas" "$programs/schemas"

ctl() { systemctl --root="$root" "$@"; }
ctl set-default graphical.target
# Buildroot enables whatever its programs bring. Keep only what the exam uses.
find "$root/etc/systemd" -path '*.wants/*' ! -name systemd-resolved.service ! -name systemd-timesyncd.service \
  ! -name NetworkManager.service ! -name wpa_supplicant.service ! -name 'systemd-resolved-*.socket' -delete
ctl enable exam-config.service exam-dns.service exam-kiosk.service nftables.service \
  exam-hardware.path exam-hardware.timer NetworkManager.service systemd-resolved.service systemd-timesyncd.service
# As in the Debian image: no text logins, no reboot by keys, no upkeep of an
# installed system, no service manager for the exam account.
ctl mask --force getty@.service serial-getty@.service console-getty.service container-getty@.service autovt@.service \
  debug-shell.service ctrl-alt-del.target NetworkManager-wait-online.service getty-static.service \
  user@.service ldconfig.service systemd-journal-catalog-update.service systemd-update-done.service \
  systemd-sysusers.service systemd-binfmt.service NetworkManager-dispatcher.service systemd-pcrphase.service \
  systemd-pcrphase-sysinit.service alsa-restore.service alsa-state.service dnsmasq.service \
  systemd-hwdb-update.service systemd-network-generator.service systemd-pstore.service
ctl --global mask --force pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service \
  wireplumber.service filter-chain.service

for unit in dbus.service dbus.socket systemd-logind.service user-runtime-dir@.service; do
  own_order='After=systemd-tmpfiles-setup.service'
  grep -q '^DefaultDependencies=no' "$root/usr/lib/systemd/system/$unit" ||
    own_order+='\nDefaultDependencies=no\nConflicts=shutdown.target\nBefore=shutdown.target'
  sed -E -e '/^(After|Wants)=/s/ ?(sysinit|basic)\.target//g' -e "s/^\[Unit\]\$/&\n$own_order/" \
    "$root/usr/lib/systemd/system/$unit" > "$root/etc/systemd/system/$unit"
done
mkdir -p "$root/etc/systemd/system-generators"
for generator in systemd-{factory-reset,fstab,getty,gpt-auto,hibernate-resume,rc-local,ssh,system-update,sysv,tpm2,debug,run,import}-generator; do
  ln -sf /dev/null "$root/etc/systemd/system-generators/$generator"
done

# The files that every start needs, in the order of use, see customize.sh.
chroot "$root" /bin/bash -euo pipefail << 'EOF'
shopt -s nullglob
with_libraries() {
  local file
  for file; do
    { /lib64/ld-linux-x86-64.so.2 --list "$file" 2>/dev/null || true; } | grep -o '/[^ ]*' || true
    echo "$file"
  done
}
tidy() {
  while read -r file; do
    [[ ! -f $file ]] || readlink -f "$file"
  done | grep -v libicudata | sed 's,^/,,' | awk '!seen[$0]++'
}
{
  with_libraries /usr/bin/cage "$(readlink -f /usr/bin/python3)" /usr/lib/python3*/site-packages/gi/_gi.*.so
  with_libraries /usr/lib/libgtk-4.so.1
  printf '%s\n' /usr/lib/girepository-1.0/*.typelib
  with_libraries /usr/lib/libwebkitgtk-6.0.so.4 /usr/libexec/webkitgtk-6.0/WebKit{Network,Web}Process /usr/bin/bwrap
  find /usr/lib/webkitgtk-6.0 /usr/lib/gio/modules -name '*.so'
} | tidy > /usr/lib/exam-kiosk/preload
{
  with_libraries /usr/bin/{bash,kmod}
  printf '%s\n' /usr/lib/modules/*/modules.*.bin /usr/lib/modules/*/kernel/{fs/autofs/autofs4,net/netfilter/nf_tables}.ko*
  with_libraries /usr/lib/systemd/systemd{,-executor,-journald,-udevd,-resolved,-logind,-timesyncd,-hostnamed} \
    /usr/bin/{udevadm,systemd-tmpfiles,dbus-daemon,setpriv} \
    /usr/sbin/{nft,dnsmasq,NetworkManager,wpa_supplicant} /usr/lib/NetworkManager/*/*.so \
    /usr/lib/security/pam_{unix,systemd}.so
  find /etc /usr/lib/systemd/system /usr/lib/udev /usr/lib/tmpfiles.d /usr/lib/exam-kiosk -type f ! -name '*.hwdb'
  sed 's,^,/,' /usr/lib/exam-kiosk/preload
  find /usr/lib/python3*/site-packages/gi -name '*.pyc'
  printf '%s\n' /usr/share/fonts/truetype/noto/NotoSans-{Regular,Bold}.ttf /usr/share/glib-2.0/schemas/gschemas.compiled
} | tidy > /tmp/startup
EOF
mv "$root/tmp/startup" "$bootdir/startup"
rm -f "$bootdir/start-size"

: > "$root/etc/machine-id"
rm -f "${root:?}/etc/resolv.conf"
echo 'nameserver 127.0.0.1' > "$root/etc/resolv.conf"
# Names are only looked up through exam-dns, not by asking the system resolver.
sed -i 's/^hosts:.*/hosts: files dns/' "$root/etc/nsswitch.conf"

# What the exam needs must be there: a missing program would only show in the hall.
for file in usr/bin/{cage,bwrap,xdg-dbus-proxy,setpriv,python3,aplay,arecord,getent,pw-play,wpctl,wireplumber} \
  usr/sbin/{nft,dnsmasq,NetworkManager,wpa_supplicant} usr/lib/security/pam_systemd.so usr/lib/gbm/dri_gbm.so; do
  [[ -e $root/$file ]] || missing+=" $file"
done
[[ -z ${missing:-} ]] || { echo "MISSING:$missing" >&2; exit 1; }
