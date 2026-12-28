#!/bin/bash
# Runs in a Fedora container. /w/root becomes the system, /w/boot the boot files.
set -euxo pipefail
release=$(rpm -E %fedora)
dnf -q -y install cpio grub2-tools-minimal findutils xz zstd kmod >/dev/null
opts=(-y --installroot=/w/root --use-host-config --releasever="$release" --setopt=install_weak_deps=False --setopt=tsflags=nodocs
  --setopt=keepcache=False --exclude='*cjk*')
mkdir -p /w/root/{proc,dev,sys,etc}
mount -t proc proc /w/root/proc; mount --bind /dev /w/root/dev
mapfile -t list < <(grep -v '^#' /src/bases/fedora.txt)
dnf "${opts[@]}" install "${list[@]}" > /w/dnf.log 2>&1 || { tail -40 /w/dnf.log; exit 1; }
tail -5 /w/dnf.log
# The kernel, boot loader and busybox are unpacked, not installed: their install
# scripts would pull in and run dracut.
mkdir -p /w/rpms /w/x /w/int
(cd /w/rpms && dnf -q download kernel-core kernel-modules-core kernel-modules kernel-modules-extra kernel-modules-internal \
  shim-x64 grub2-efi-x64-cdboot grub2-pc-modules busybox --arch x86_64 --arch noarch)
ls -l /w/rpms
for f in /w/rpms/{kernel-core,kernel-modules-core,kernel-modules-[0-9],kernel-modules-extra-[0-9]}*.rpm; do rpm2cpio "$f" | (cd /w/root && cpio -idmu --quiet); done
for f in /w/rpms/{shim,grub2,busybox}*.rpm; do rpm2cpio "$f" | (cd /w/x && cpio -idmu --quiet); done
version=$(basename /w/root/usr/lib/modules/*); m=/w/root/usr/lib/modules/$version
# Fedora keeps the pretend devices that our tests use in its "internal" package.
rpm2cpio /w/rpms/kernel-modules-internal*.rpm | (cd /w/int && cpio -idmu --quiet)
for t in mac80211_hwsim vivid hci_vhci v4l2-tpg videobuf2-dma-contig; do
  if find "$m" -name "$t.ko*" | grep -q .; then echo "have $t"; continue; fi
  f=$(find /w/int -name "$t.ko*" | head -1); [[ -n $f ]] || { echo "NO $t"; continue; }
  d=$m/${f#*/modules/"$version"/}; mkdir -p "$(dirname "$d")"; cp "$f" "$d"
done
depmod -b /w/root "$version"
find /w/x \( -name '*.efi' -o -name boot_hybrid.img \) -exec ls -l {} +
cp "$m/vmlinuz" /w/boot/vmlinuz
cp "$(find /w/x -name shimx64.efi | head -1)" "$(find /w/x -name mmx64.efi | head -1)" /w/boot/
cp "$(find /w/x -name gcdx64.efi | head -1)" /w/boot/grubx64.efi
cp /w/x/usr/lib/grub/i386-pc/boot_hybrid.img /w/boot/
grub2-mkimage -d /w/x/usr/lib/grub/i386-pc -O i386-pc-eltorito -p /boot/grub -o /w/boot/eltorito.img \
  biosdisk iso9660 part_gpt part_msdos normal linux search all_video test
cp "$(find /w/x -name 'busybox*' -type f -path '*bin*' | head -1)" /w/busybox
rpm --root /w/root -qa --qf '%{SIZE}\t%{NAME}\t%{VERSION}-%{RELEASE}\n' | sort -rn > /w/boot/packages.manifest
umount /w/root/proc /w/root/dev
rm -rf /w/root/var/cache/dnf /w/root/var/cache/libdnf5
