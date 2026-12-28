#!/usr/bin/python3
"""trim.py ROOT OPTION...  Experiment: removes parts of the unpacked system.
Options: laptop (what no laptop needs), nonvidia, no3d, floor (no firmware)."""
import fnmatch, glob, os, pathlib, re, shutil, subprocess, sys
root = pathlib.Path(sys.argv[1]); options = set(sys.argv[2:])
kernel = next((root / "usr/lib/modules").iterdir()); fw = root / "usr/lib/firmware"

def size():
    return int(subprocess.check_output(["du", "-sb", "--apparent-size", root]).split()[0]) / 1e6

def drop(*patterns, base=root):
    before = size(); missing = []
    for pattern in patterns:
        found = glob.glob(str(base / pattern))
        if not found: missing.append(pattern)
        for path in found:
            if not os.path.lexists(path): continue  # reached through a link and gone already
            if os.path.isdir(path) and not os.path.islink(path): shutil.rmtree(path)
            else: os.unlink(path)
    print("dropped %7.1f MB raw: %s%s" % (before - size(), " ".join(patterns)[:90], "  NOT FOUND: " + " ".join(missing) if missing else ""))

def info(path, field):
    return subprocess.run(["modinfo", "-F", field, path], capture_output=True, text=True).stdout.split()

def modules():
    keep_scsi = {"sd_mod", "sr_mod", "scsi_mod", "scsi_common", "sg", "virtio_scsi", "scsi_transport_spi"}
    gone_dirs = """drivers/infiniband drivers/comedi drivers/atm drivers/scsi drivers/target drivers/message drivers/mtd
      drivers/md drivers/edac drivers/w1 drivers/xen drivers/vfio drivers/vhost drivers/vdpa drivers/nvdimm drivers/dax drivers/cxl
      drivers/firewire drivers/pcmcia drivers/isdn drivers/hwmon drivers/watchdog drivers/crypto drivers/staging drivers/hv drivers/uio
      drivers/media/dvb-frontends drivers/media/dvb-core drivers/media/tuners drivers/media/radio drivers/media/pci drivers/media/firewire
      drivers/media/usb drivers/net/arcnet drivers/net/fddi drivers/net/fjes drivers/net/hyperv drivers/net/ieee802154 drivers/net/can drivers/net/wan
      drivers/net/xen-netback drivers/net/vmxnet3 drivers/net/bonding drivers/net/team drivers/net/vxlan drivers/net/wireguard drivers/net/ovpn
      drivers/net/ppp drivers/net/slip drivers/net/plip drivers/net/hamradio drivers/net/ethernet
      net/atm net/appletalk net/ax25 net/netrom net/rose net/can net/batman-adv net/sctp net/dccp net/tipc net/rds net/ceph net/9p
      net/openvswitch net/sunrpc net/l2tp net/mpls net/ieee802154 net/mac802154 net/6lowpan net/lapb net/x25 net/netfilter/ipvs net/smc
      net/phonet net/key net/vmw_vsock net/hsr net/dsa net/kcm fs virt""".split()
    keep_dirs = """drivers/net/ethernet/realtek drivers/net/ethernet/atheros drivers/net/ethernet/aquantia drivers/net/ethernet/marvell/sky2.ko
      drivers/net/ethernet/marvell/skge.ko drivers/net/ethernet/broadcom/tg3.ko drivers/net/ethernet/broadcom/b44.ko
      drivers/net/ethernet/intel/e1000 drivers/net/ethernet/intel/e1000e drivers/net/ethernet/intel/igb drivers/net/ethernet/intel/igc
      drivers/net/ethernet/intel/e100.ko drivers/net/ethernet/jme.ko drivers/net/ethernet/via drivers/net/ethernet/nvidia drivers/net/ethernet/sis
      drivers/net/ethernet/asix drivers/net/ethernet/stmicro drivers/net/ethernet/amd drivers/net/ethernet/mellanox/NONE
      drivers/media/usb/uvc drivers/media/usb/gspca drivers/media/pci/intel drivers/staging/rtl8723bs drivers/staging/media
      fs/squashfs fs/overlayfs fs/isofs fs/nls fs/fat fs/exfat fs/efivarfs fs/autofs fs/fuse fs/configfs fs/pstore fs/binfmt_misc.ko fs/udf fs/ext4 fs/jbd2""".split()
    under = lambda rel, dirs: any(rel == d or rel.startswith(d + "/") or rel.startswith(d + ".") for d in dirs)
    every = {}
    for path in sorted((kernel / "kernel").rglob("*.ko*")):
        every[path.name.split(".ko")[0].replace("-", "_")] = path
    keep = set()
    for name, path in every.items():
        rel = str(path.relative_to(kernel / "kernel"))
        if not under(rel, gone_dirs) or under(rel, keep_dirs) or name in keep_scsi: keep.add(name)
    needs, named, todo = {}, {}, list(every)
    for name in todo:
        needs[name] = [n.replace("-", "_") for n in ",".join(info(every[name], "depends")).split(",") if n]
        named[name] = info(every[name], "firmware")
    todo = list(keep)
    while todo:
        for other in needs[todo.pop()]:
            if other in every and other not in keep: keep.add(other); todo.append(other)
    before = size(); kept_fw = {f for n in keep for f in named[n]}
    for name, path in every.items():
        if name not in keep: path.unlink()
    print("dropped %7.1f MB raw: %d of %d modules" % (before - size(), len(every) - len(keep), len(every)))
    lost = {f for n in every if n not in keep for f in named[n]} - kept_fw
    before = size(); count = 0
    for name in lost:
        for path in glob.glob(str(fw / name)):
            if os.path.isfile(path) or os.path.islink(path): os.unlink(path); count += 1
    print("dropped %7.1f MB raw: %d firmware files that only those modules name" % (before - size(), count))
    return kept_fw

def intel_wifi(named):
    """The driver starts with the newest file that it knows and keeps to it. c107 is its newest."""
    newest = {}
    for item in named:
        found = re.fullmatch(r"(?:.*/)?(iwlwifi-.*?)-(c?)(\d+)\.ucode", item)
        if found: newest[found[1]] = max(newest.get(found[1], 0), int(found[3]))
    print("newest Intel Wi-Fi firmware that the driver names:", sorted(newest.items()))
    groups = {}
    for path in [q for q in fw.rglob("iwlwifi-*.ucode") if not q.is_symlink()]:
        found = re.fullmatch(r"(iwlwifi-.*?)-(c?)(\d+)\.ucode", path.name)
        groups.setdefault(found[1], []).append((int(found[3]), path))
    before = size()
    for name, files in groups.items():
        usable = [f for f in files if f[0] <= newest.get(name, 107)] or files
        best = max(usable)
        for f in files:
            if f != best: f[1].unlink()
    print("dropped %7.1f MB raw: older Intel Wi-Fi firmware, kept %d" % (before - size(), len(groups)))

if "laptop" in options:
    named = modules()
    pathlib.Path("/tmp/named-firmware").write_text("\n".join(sorted(named)))
    intel_wifi(named)
    before = size()
    for path in list((fw / "rtw89").glob("rtw*.bin")) + list((fw / "i915").glob("*.bin")):
        if str(path.relative_to(fw)) not in named: path.unlink()
    print("dropped %7.1f MB raw: rtw89 and i915 firmware that the drivers do not name" % (before - size()))
    # routers, phones, TV boxes and servers
    drop("ath10k/WCN3990", "ath10k/QCA4019", "ath10k/QCA9984", "ath10k/QCA9888", "ath10k/QCA99X0", "ath11k/IPQ*", "ath11k/QCN9074", "ath11k/WCN6750",
         "ath12k/IPQ*", "ath12k/QCN*", "mediatek/mt8*", "mediatek/mt798*", "mediatek/mt7996", "mediatek/mt7915*", "mediatek/mt7916*", "mediatek/mt7615*",
         "mediatek/mt7622*", "ti", "ti-connectivity", "arm", "cnm", "amphion", "powervr", "meson", "rockchip", "cadence", "moxa", "cxgb*", "aeonsemi", "airoha",
         "morsemicro", "wfx", "ueagle-atm", "nvidia/tegra*", "nxp", "libertas", "mwl8k", "go7007", "dvb*", "v4l*", "as102*", "hfi1*", base=fw)
    drop("amdgpu/aldebaran*", "amdgpu/arcturus*", "amdgpu/gc_9_4_*", "amdgpu/gc_9_5_*", "amdgpu/sdma_4_4_*", "amdgpu/psp_13_0_6*", "amdgpu/psp_13_0_12*",
         "amdgpu/psp_13_0_14*", "amdgpu/vcn_4_0_3*", "amdgpu/vcn_5_0_1*", base=fw)
    drop("nvidia/*/gsp/gsp-535*", base=fw)
    # programs that only install or translate
    drop("usr/share/locale/*", "usr/lib/udev/hwdb.d", "usr/bin/perl*", "usr/share/perl*", "usr/lib/x86_64-linux-gnu/perl*", "usr/bin/apt*", "usr/bin/dpkg*",
         "usr/lib/perl5", "usr/share/licenses", "usr/lib/apt", "usr/lib/dpkg", "usr/lib/x86_64-linux-gnu/libapt-*", "var/lib/dpkg", "var/lib/apt", "var/cache/*", "usr/include", "usr/share/bash-completion", "usr/lib/sysimage/rpm", "var/lib/pacman", "usr/share/i18n", "usr/share/zsh", "usr/share/licenses")
    fonts = root / "usr/share/fonts"; before = size()
    good = re.compile(r"Noto(Sans|Serif)-(Regular|Bold|Italic|BoldItalic)|NotoSansMono-(Regular|Bold)|Noto(Sans|Serif|SansMono)(-Italic)?(\[.*\])?|NotoSans(Devanagari|Bengali|Tamil|Telugu|Kannada|Malayalam|Gujarati|Gurmukhi|Oriya|Arabic|Math|Symbols|Symbols2)(-Regular|-Bold|\[.*\])")
    for path in list(fonts.rglob("Noto*.[to]tf")):
        if not good.fullmatch(path.stem): path.unlink()
    print("dropped %7.1f MB raw: fonts of rare scripts" % (before - size()))
if "nonvidia" in options:
    drop("nvidia/*/gsp/*", base=fw)
if "no3d" in options:
    drop("usr/lib/x86_64-linux-gnu/libLLVM*", "usr/lib/x86_64-linux-gnu/libz3*", "usr/lib/x86_64-linux-gnu/libgallium*", "usr/lib/x86_64-linux-gnu/dri", "usr/lib/x86_64-linux-gnu/gbm")
if "floor" in options:
    drop("*", base=fw)
# Links to files that are gone
gone = [p for p in fw.rglob("*") if p.is_symlink() and not p.exists()]
for path in gone: path.unlink()
print("removed %d dead links; %.1f MB raw left, firmware %s" % (len(gone), size(), subprocess.check_output(["du", "-shb", fw], text=True).split()[0]))
subprocess.run(["sh", "-c", f"find '{kernel}/kernel' -name '*.ko.xz' -print0 | xargs -0 -r -P 4 -n 50 xz -d"], check=True)
subprocess.run(["depmod", "-b", root, kernel.name], check=True)
