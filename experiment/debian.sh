#!/bin/bash
# experiment/debian.sh SUITE: turns this checkout into a Debian build.
set -euo pipefail
suite=${1%%-*}
backports=$([[ $1 == *-backports ]] && echo yes || true)
python3 - "$suite" "$backports" <<'P'
import re,sys
suite=sys.argv[1]; bpo=sys.argv[2]
def e(p,*prs):
    s=open(p).read()
    for a,b in prs:
        assert a in s,(p,a); s=s.replace(a,b)
    open(p,'w').write(s)
s=open('build.sh').read()
s=s.replace('suite=resolute','suite='+suite).replace('mirror=https://snapshot.ubuntu.com/ubuntu/$snapshot','mirror=https://deb.debian.org/debian')
s=s.replace('--components=main,universe','--components=main,non-free-firmware').replace('ubuntu-archive-keyring.gpg','debian-archive-keyring.gpg')
i=s.index('    "deb $mirror $suite main universe"'); j=s.index('}\n',i)
s=s[:i]+'    "deb $mirror $suite main non-free-firmware" \\\n    "deb https://security.debian.org/debian-security $suite-security main non-free-firmware"'+(' \\\n    "deb $mirror $suite-backports main non-free-firmware"' if bpo else '')+'\n'+s[j:]
open('build.sh','w').write(s)
p=open('packages.txt').read()
p=re.sub(r'(?m)^linux-image-generic$','linux-image-amd64',p)
p=re.sub(r'(?m)^linux-firmware$','\n'.join('firmware-'+x for x in ('misc-nonfree','iwlwifi','realtek','atheros','mediatek','brcm80211','amd-graphics','intel-graphics','intel-misc','nvidia-graphics','sof-signed','libertas')),p)
if bpo: p=re.sub(r'(?m)^(linux-image-amd64|firmware-(?!sof-signed)\S+)$',r'\1/trixie-backports',p)
open('packages.txt','w').write(p)
s=open('customize.sh').read()
s=s.replace('grub2-common libdevmapper1.02.1','grub2-common grub-common shim-helpers-amd64-signed libdevmapper1.02.1')
s=s.replace('shimx64.efi.signed.latest','shimx64.efi.signed').replace('shim/mmx64.efi"','shim/mmx64.efi.signed"')
open('customize.sh','w').write(s)
s=open('early/build.sh').read()
s=s.replace("path=$path.zst","path=$path.xz").replace("*.ko.zst","*.ko.xz").replace('zstd -dqf "$source/$module" -o "$target/${module%.zst}"','xz -dc "$source/$module" > "$target/${module%.xz}"')
open('early/build.sh','w').write(s)
d=open('early/drivers.txt').read().replace('drivers/usb/host/xhci-pci-renesas.ko\ndrivers/usb/host/xhci-plat-hcd.ko\n','drivers/usb/host\n').replace('drivers/ata/ahci.ko','drivers/ata/ahci.ko\ndrivers/scsi/sd_mod.ko\ndrivers/scsi/sr_mod.ko\ndrivers/block/loop.ko\nfs/squashfs')
open('early/drivers.txt','w').write(d)
s=open('early/init').read()
s=s.replace('modprobe usb-storage','modprobe -a xhci_pci ehci_pci loop squashfs sd_mod\nmodprobe usb-storage')
a='! mount -t squashfs -o ro,nodev,threads=multi /dev/loop0 "$live/system"'
assert a in s
s=s.replace(a,'! { mount -t squashfs -o ro,nodev,threads=multi /dev/loop0 "$live/system" || { echo "exam-init: no threads option"; mount -t squashfs -o ro,nodev /dev/loop0 "$live/system"; }; }')
open('early/init','w').write(s)
if suite=='trixie': e('overlay/etc/pam.d/exam-kiosk',('class=user-early-light','class=user-early'))
P
chmod +x early/build.sh
