#!/bin/bash
# finish.sh ROOT BOOTDIR: what customize.sh does for Debian, for the other bases.
set -euo pipefail
root=${1:?} bootdir=${2:?}
here=$(cd "$(dirname "$0")/.." && pwd)
# Same treatment as the Debian image: firmware unpacked, no manuals, no files for developers.
fw=$root/usr/lib/firmware
if [[ -d $fw ]]; then
  find "$fw" -type l \( -name '*.xz' -o -name '*.zst' \) | while read -r l; do
    t=$(readlink "$l"); t=${t%.xz}; t=${t%.zst}; n=${l%.xz}; n=${n%.zst}; unlink "$l"; ln -sf "$t" "$n"; done
  find "$fw" -type f -name '*.xz' -print0 | xargs -0 -r -P4 -n50 xz -df
  find "$fw" -type f -name '*.zst' -print0 | xargs -0 -r -P4 -n50 zstd -dq --rm
fi
for unused in share/man share/doc share/info share/gtk-doc share/help share/gir-1.0 include lib/pkgconfig lib/cmake lib64/pkgconfig lib64/cmake; do
  rm -rf "${root:?}/usr/$unused"
done
find "${root:?}/usr/lib" -name '*.a' -delete
[[ ! -d $root/usr/lib64 || -L $root/usr/lib64 ]] || find "${root:?}/usr/lib64" -name '*.a' -delete

mount --bind /dev "$root/dev"; mount -t proc proc "$root/proc"
trap 'umount "$root/dev" "$root/proc"' EXIT
# Both bases ship some settings as links into /usr.
for name in nsswitch.conf resolv.conf hosts hostname; do [[ ! -L $root/etc/$name ]] || unlink "$root/etc/$name"; done
cp -r --no-preserve=ownership "$here/overlay/." "$root/"
install -d "$root/usr/lib/exam-kiosk/apps"; : > "$bootdir/apps"
echo exam > "$root/etc/hostname"
printf '127.0.0.1 localhost exam\n::1 localhost\n' > "$root/etc/hosts"
# Names must go through exam-dns, so the resolver's own module stays out.
printf 'passwd: files systemd\ngroup: files systemd\nshadow: files\nhosts: files dns\nnetworks: files\nprotocols: files\nservices: files\n' > "$root/etc/nsswitch.conf"
printf 'auth required pam_deny.so\naccount required pam_unix.so\nsession required pam_unix.so\nsession required pam_systemd.so class=user-early\n' > "$root/etc/pam.d/exam-kiosk"
[[ -e $root/usr/sbin/init || -L $root/usr/sbin/init ]] || ln -s ../lib/systemd/systemd "$root/usr/sbin/init"
chroot "$root" useradd --uid 1000 --create-home --shell /usr/sbin/nologin exam
chroot "$root" usermod --lock root
chroot "$root" glib-compile-schemas /usr/share/glib-2.0/schemas
chroot "$root" fc-cache -s || true
chroot "$root" dnsmasq --version | grep -i 'compile time' -A1 || true

# The firewall as Debian starts it: early, and from the file that exam-config expects.
# Fedora's own unit reads /etc/sysconfig/nftables.conf instead, so the rules were silently missing.
cat > "$root/etc/systemd/system/nftables.service" << 'EOF'
[Unit]
Description=Firewall
Wants=network-pre.target
Before=network-pre.target shutdown.target
Conflicts=shutdown.target
DefaultDependencies=no
[Service]
Type=oneshot
RemainAfterExit=yes
StandardInput=null
ProtectSystem=full
ProtectHome=true
ExecStart=/usr/sbin/nft -f /etc/nftables.conf
[Install]
WantedBy=sysinit.target
EOF
# NetworkManager must not replace /etc/resolv.conf, which leads to exam-dns.
printf '[main]\ndns=systemd-resolved\nrc-manager=unmanaged\n' > "$root/etc/NetworkManager/conf.d/30-names.conf"
ln -sf /dev/null "$root/etc/udev/rules.d/90-vconsole.rules"

sc() { systemctl --root="$root" "$@" 2>&1 | grep -v '^Created\|^Removed' || true; }
sc set-default graphical.target
for unit in exam-config exam-dns exam-kiosk nftables exam-hardware.path exam-hardware.timer NetworkManager systemd-resolved systemd-timesyncd dbus-broker; do
  sc enable "$unit"
done
for unit in systemd-networkd.service systemd-networkd.socket systemd-homed systemd-userdbd.socket systemd-oomd dnsmasq systemd-boot-update; do
  sc disable "$unit"
done
sc mask getty@.service serial-getty@.service console-getty.service container-getty@.service autovt@.service debug-shell.service \
  ctrl-alt-del.target NetworkManager-wait-online.service fstrim.timer user@.service ldconfig.service \
  systemd-journal-catalog-update.service systemd-update-done.service systemd-sysusers.service systemd-binfmt.service \
  NetworkManager-dispatcher.service systemd-pcrphase.service systemd-pcrphase-sysinit.service alsa-restore.service alsa-state.service \
  systemd-vconsole-setup.service systemd-userdbd.service systemd-userdbd.socket systemd-homed.service systemd-homed-firstboot.service systemd-firstboot.service \
  authselect-apply-changes.service fips-crypto-policy-overlay.service rtkit-daemon.service systemd-boot-clear-sysfail.service systemd-confext.service \
  systemd-sysext.service systemd-network-generator.service systemd-pstore.service systemd-journald-audit.socket systemd-journalctl-metrics.socket \
  systemd-report-basic.socket systemd-report-cgroup.socket systemd-report-files.socket \
  var-lib-machines.mount systemd-machined.service systemd-machined.socket systemd-importd.socket systemd-sysupdated.socket \
  systemd-hwdb-update.service systemd-oomd.service systemd-oomd.socket man-db.timer shadow.timer archlinux-keyring-wkd-sync.timer \
  systemd-networkd-persistent-storage.service systemd-tpm2-setup.service systemd-tpm2-setup-early.service systemd-pcrmachine.service
sc --global mask pipewire.socket pipewire.service pipewire-pulse.socket pipewire-pulse.service wireplumber.service filter-chain.service
echo "enabled: $(systemctl --root="$root" list-unit-files --state=enabled --no-legend | awk '{print $1}' | paste -sd' ')"

units=$root/usr/lib/systemd/system
for unit in dbus-broker.service dbus.socket systemd-logind.service user-runtime-dir@.service; do
  own_order='After=systemd-tmpfiles-setup.service'
  grep -qE '^DefaultDependencies=(no|false)' "$units/$unit" ||
    own_order+='\nDefaultDependencies=no\nConflicts=shutdown.target\nBefore=shutdown.target'
  sed -E -e '/^(After|Wants|Requires)=/s/ ?(sysinit|basic)\.target//g' -e "s/^\[Unit\]\$/&\n$own_order/" "$units/$unit" > "$root/etc/systemd/system/$unit"
done
ln -sfn /etc/systemd/system/dbus-broker.service "$root/etc/systemd/system/dbus.service"
mkdir -p "$root/etc/systemd/system-generators"
for g in systemd-{factory-reset,fstab,getty,gpt-auto,hibernate-resume,rc-local,ssh,system-update,sysv,tpm2,import,run,cryptsetup,integritysetup,veritysetup,bless-boot}-generator; do
  ln -sf /dev/null "$root/etc/systemd/system-generators/$g"
done

chroot "$root" /bin/bash -euo pipefail << 'EOF'
shopt -s nullglob
lib=/usr/lib64; [[ -e $lib/libgtk-4.so.1 ]] || lib=/usr/lib
gi=$(python3 -c 'import gi; print(gi.__path__[0])')
webkit=$(dirname "$(find /usr/lib /usr/lib64/ /usr/libexec -name WebKitWebProcess -path '*6.0*' 2>/dev/null | sed -n 1p)")
echo "lib=$lib gi=$gi webkit=$webkit"
with_libraries() {
  local file
  for file; do
    { ldd "$file" 2>/dev/null || true; } | grep -o '/[^ ]*' || true
    echo "$file"
  done
}
tidy() {
  while read -r file; do
    [[ ! -f $file ]] || readlink -f "$file"
  done | grep -v libicudata | sed 's,^/,,' | awk '!seen[$0]++'
}
{
  with_libraries /usr/bin/cage "$(readlink -f /usr/bin/python3)" "$gi"/_gi.*.so
  with_libraries "$lib/libgtk-4.so.1"
  printf '%s\n' "$lib"/girepository-1.0/*.typelib
  with_libraries "$lib/libwebkitgtk-6.0.so.4" "$webkit"/WebKit{Network,Web}Process /usr/bin/bwrap
  find "$lib/webkitgtk-6.0" "$lib/gio/modules" -name '*.so'
} | tidy > /usr/lib/exam-kiosk/preload
{
  with_libraries /usr/bin/{bash,kmod}
  with_libraries /usr/lib/systemd/systemd{,-executor,-journald,-udevd,-resolved,-logind,-timesyncd,-hostnamed} \
    /usr/bin/{udevadm,systemd-tmpfiles,dbus-broker,dbus-broker-launch,setpriv} \
    /usr/sbin/{nft,dnsmasq,NetworkManager,wpa_supplicant} "$lib"/NetworkManager/*/*.so \
    "$lib"/security/pam_{unix,systemd}.so
  find /etc /usr/lib/systemd/system /usr/lib/udev /usr/lib/tmpfiles.d /usr/lib/exam-kiosk -type f ! -name '*.hwdb'
  sed 's,^,/,' /usr/lib/exam-kiosk/preload
  find "$gi" -name '*.pyc'
  find /usr/share/fonts \( -name 'NotoSans-Regular.ttf' -o -name 'NotoSans-Bold.ttf' -o -name 'NotoSans\[*' \)
  echo /usr/share/glib-2.0/schemas/gschemas.compiled
} | tidy > /tmp/startup
wc -l /usr/lib/exam-kiosk/preload /tmp/startup
EOF
{
  (cd "$root" && find usr/lib/modules -name 'modules.*.bin' -o -name 'autofs4.ko*' -o -name 'nf_tables.ko*')
  cat "$root/tmp/startup"
} > "$bootdir/startup"
unlink "$root/tmp/startup"
: > "$root/etc/machine-id"
echo 'nameserver 127.0.0.1' > "$root/etc/resolv.conf"
