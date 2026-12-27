#!/bin/bash
# Called by mmdebstrap once the packages are installed. $1 is the new system.
set -euo pipefail
root=${1:?} overlay=${2:?} bootdir=${3:?}

cp -r --no-preserve=ownership "$overlay/." "$root/"
# Launchers for the exam apps, see "Adding an exam app" in README.md.
install -d "$root/usr/lib/exam-kiosk/apps"
for launcher in "$overlay"/../apps/*.launch; do
  [[ -e $launcher ]] || continue
  name=$(basename "$launcher" .launch)
  install -m 0755 "$launcher" "$root/usr/lib/exam-kiosk/apps/$name"
done
ls "$root/usr/lib/exam-kiosk/apps" > "$bootdir/apps"
echo exam > "$root/etc/hostname"
printf '127.0.0.1 localhost exam\n::1 localhost\n' > "$root/etc/hosts"

# The browser account: no password, no login shell, no sudo on the system.
chroot "$root" useradd --uid 1000 --create-home --shell /usr/sbin/nologin exam
chroot "$root" passwd --lock root >/dev/null
chroot "$root" /usr/lib/x86_64-linux-gnu/glib-2.0/glib-compile-schemas /usr/share/glib-2.0/schemas

systemctl --root="$root" set-default graphical.target
systemctl --root="$root" enable exam-config.service exam-dns.service exam-kiosk.service nftables.service \
  exam-hardware.path exam-hardware.timer \
  NetworkManager.service systemd-resolved.service systemd-timesyncd.service
# No text logins, no reboot by Ctrl+Alt+Del, no background maintenance.
systemctl --root="$root" mask getty@.service serial-getty@.service console-getty.service \
  container-getty@.service autovt@.service debug-shell.service ctrl-alt-del.target \
  NetworkManager-wait-online.service getty-static.service apt-daily.timer apt-daily-upgrade.timer \
  dpkg-db-backup.timer e2scrub_all.timer e2scrub_reap.service fstrim.timer
# No service manager for the exam account: nothing uses it, and the session would
# wait for it. An app that needs a session bus can use dbus-run-session.
systemctl --root="$root" mask user@.service
# Work that is only useful on an installed system, but would run at every live start.
systemctl --root="$root" mask ldconfig.service systemd-journal-catalog-update.service \
  systemd-update-done.service systemd-sysusers.service systemd-binfmt.service \
  NetworkManager-dispatcher.service systemd-pcrphase.service \
  systemd-pcrphase-sysinit.service alsa-restore.service alsa-state.service
# The sound programs that run-apps starts belong to the exam session.
systemctl --root="$root" --global mask pipewire.socket pipewire.service pipewire-pulse.socket \
  pipewire-pulse.service wireplumber.service filter-chain.service

# Let the login services, which the exam session needs, start without waiting for
# the rest of the basic system.
# dbus already states its own order; the others would get it by default.
for unit in dbus.service dbus.socket systemd-logind.service user-runtime-dir@.service; do
  own_order='After=systemd-tmpfiles-setup.service'
  grep -q '^DefaultDependencies=no' "$root/usr/lib/systemd/system/$unit" ||
    own_order+='\nDefaultDependencies=no\nConflicts=shutdown.target\nBefore=shutdown.target'
  sed -E -e '/^(After|Wants)=/s/ ?(sysinit|basic)\.target//g' -e "s/^\[Unit\]\$/&\n$own_order/" \
    "$root/usr/lib/systemd/system/$unit" > "$root/etc/systemd/system/$unit"
done
# These look for disks, consoles and settings of an installed system at every start.
mkdir -p "$root/etc/systemd/system-generators"
for generator in systemd-{factory-reset,fstab,getty,gpt-auto,hibernate-resume,rc-local,ssh,system-update,sysv,tpm2}-generator; do
  ln -sf /dev/null "$root/etc/systemd/system-generators/$generator"
done

# Files that every start needs. "startup" lists all of them; build.sh puts them
# first in the system image. "preload" lists those of the browser, which "first"
# also unpacks ahead of time. Both are in the order of use.
chroot "$root" /bin/bash -euo pipefail << 'EOF'
shopt -s nullglob
lib=/usr/lib/x86_64-linux-gnu
with_libraries() {
  local file
  for file; do
    { ldd "$file" 2>/dev/null || true; } | grep -o '/[^ ]*' || true
    echo "$file"
  done
}
# Paths without the leading slash, each once. ICU's 32 MB data file is left out
# because only a little of it is used.
tidy() {
  while read -r file; do
    [[ ! -f $file ]] || readlink -f "$file"
  done | grep -v libicudata | sed 's,^/,,' | awk '!seen[$0]++'
}
{
  with_libraries /usr/bin/cage "$(readlink -f /usr/bin/python3)" /usr/lib/python3/dist-packages/gi/_gi.*.so
  with_libraries "$lib/libgtk-4.so.1"
  printf '%s\n' "$lib"/girepository-1.0/*.typelib
  with_libraries "$lib/libwebkitgtk-6.0.so.4" "$lib"/webkitgtk-6.0/WebKit{Network,Web}Process /usr/bin/bwrap
  find "$lib/webkitgtk-6.0/injected-bundle" "$lib/gio/modules" -name '*.so'
} | tidy > /usr/lib/exam-kiosk/preload
{
  with_libraries /usr/bin/{bash,kmod}
  printf '%s\n' /usr/lib/modules/*/modules.*.bin /usr/lib/modules/*/kernel/{fs/autofs/autofs4,net/netfilter/nf_tables}.ko*
  with_libraries /usr/lib/systemd/systemd{,-executor,-journald,-udevd,-resolved,-logind,-timesyncd,-hostnamed} \
    /usr/bin/{udevadm,systemd-tmpfiles,dbus-daemon,setpriv} \
    /usr/sbin/{nft,dnsmasq,NetworkManager,wpa_supplicant} "$lib"/NetworkManager/*/*.so \
    "$lib"/security/pam_{unix,systemd}.so
  find /etc /usr/lib/systemd/system /usr/lib/udev /usr/lib/tmpfiles.d /usr/lib/exam-kiosk -type f \
    ! -path '/etc/apt/*' ! -name '*.hwdb'
  sed 's,^,/,' /usr/lib/exam-kiosk/preload
  find /usr/lib/python3/dist-packages/gi -name '*.pyc'
  printf '%s\n' /usr/share/fonts/truetype/noto/NotoSans-{Regular,Bold}.ttf /usr/share/glib-2.0/schemas/gschemas.compiled
} | tidy > /tmp/startup
EOF
mv "$root/tmp/startup" "$bootdir/startup"

kernel=$(basename "$(echo "$root"/boot/vmlinuz-*)")
version=${kernel#vmlinuz-}
[[ -d $root/usr/lib/modules/$version ]] || { echo "expected exactly one kernel" >&2; exit 1; }
cp "$root/boot/$kernel" "$bootdir/vmlinuz"
chroot "$root" dpkg-query -W > "$bootdir/packages.manifest"

# Debian splits firmware into many packages. Stop if a kind that laptops need for
# screen, Wi-Fi, Bluetooth or sound is missing.
for kind in amdgpu ath10k ath11k ath12k brcm/brcmfmac i915 xe intel/ibt- intel/sof iwlwifi mediatek/BT_ mediatek/WIFI_ \
  mrvl nvidia qca/ rtl_bt/ rtw88/ rtw89/ cirrus/cs35l ti/tas2781,TAS2XXX,TIAS; do
  found=$(IFS=,; for name in $kind; do find "$root/usr/lib/firmware" -path "$root/usr/lib/firmware*/$name*" -print -quit; done)
  [[ -n $found ]] || missing_firmware+=" $kind"
done
[[ -z ${missing_firmware:-} ]] || { echo "missing firmware:$missing_firmware" >&2; exit 1; }

# Boot loaders come from the same dated archive but are not installed.
tmp=$root/tmp/bootloaders
mkdir -p "$tmp/debs" "$tmp/x"
(cd "$tmp/debs" && APT_CONFIG=$MMDEBSTRAP_APT_CONFIG apt-get download -o APT::Sandbox::User=root \
  shim-signed grub-efi-amd64-signed grub-pc-bin grub2-common grub-common shim-helpers-amd64-signed libdevmapper1.02.1 busybox-static)
for deb in "$tmp"/debs/*.deb; do
  dpkg-deb -x "$deb" "$tmp/x"
  # shellcheck disable=SC2016
  dpkg-deb -W --showformat='${Package}\t${Version}\n' "$deb" >> "$bootdir/packages.manifest"
done
cp "$tmp/x/usr/lib/shim/shimx64.efi.signed" "$bootdir/shimx64.efi"
cp "$tmp/x/usr/lib/shim/mmx64.efi.signed" "$bootdir/mmx64.efi"
cp "$tmp/x/usr/lib/grub/x86_64-efi-signed/gcdx64.efi.signed" "$bootdir/grubx64.efi"
cp "$tmp/x/usr/lib/grub/i386-pc/boot_hybrid.img" "$bootdir/"
chroot "$root" env LD_LIBRARY_PATH=/tmp/bootloaders/x/usr/lib/x86_64-linux-gnu \
  /tmp/bootloaders/x/usr/bin/grub-mkimage \
  -d /tmp/bootloaders/x/usr/lib/grub/i386-pc -O i386-pc-eltorito -p /boot/grub \
  -o /tmp/bootloaders/eltorito.img \
  biosdisk iso9660 part_gpt part_msdos normal linux search all_video test
cp "$tmp/eltorito.img" "$bootdir/"
"$overlay/../early/build.sh" "$root" "$tmp/x/usr/bin/busybox" "$bootdir/initrd.img"

# The kernel and initramfs live on the ISO itself, so drop the copies.
rm -rf "${root:?}/tmp/bootloaders"
rm -f "${root:?}"/boot/vmlinuz* "${root:?}"/boot/initrd.img* "${root:?}"/boot/System.map* \
  "${root:?}"/var/log/dpkg.log "${root:?}"/var/log/alternatives.log \
  "${root:?}"/var/cache/ldconfig/aux-cache "${root:?}"/var/lib/dbus/machine-id
# Remote-tape helper link, unused here. Some build machines unpack it differently.
rm -f "${root:?}/etc/rmt"
: > "$root/etc/machine-id"
# All programs ask exam-dns, which only knows the allowed hosts.
rm -f "${root:?}/etc/resolv.conf"
echo 'nameserver 127.0.0.1' > "$root/etc/resolv.conf"
