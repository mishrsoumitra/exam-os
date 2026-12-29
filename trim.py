#!/usr/bin/python3
"""trim.py ROOT STARTUP: removes from the unpacked system what no student laptop needs.

Debian ships drivers and firmware for every kind of computer. This drops those of
servers, routers, phones and TV boxes, older copies of firmware, translations,
the package tools, and fonts of rare scripts. STARTUP is the list of files that
every start needs. It stops if a rule no longer matches anything, or if it would
take away a file that something else still points to.
"""
import fnmatch
import os
import pathlib
import re
import shutil
import subprocess
import sys

# Kernel modules, as folders or files below kernel/. KEEP wins over DROP, and a
# module that a kept one needs always stays.
DROP_MODULES = """
drivers/infiniband drivers/comedi drivers/atm drivers/scsi drivers/target drivers/message drivers/mtd drivers/md
drivers/edac drivers/w1 drivers/xen drivers/vfio drivers/vhost drivers/vdpa drivers/nvdimm drivers/dax drivers/cxl
drivers/firewire drivers/pcmcia drivers/hwmon drivers/watchdog drivers/crypto drivers/staging drivers/hv drivers/uio
drivers/media/dvb-frontends drivers/media/dvb-core drivers/media/tuners drivers/media/radio drivers/media/pci
drivers/media/firewire drivers/media/usb
drivers/net/arcnet drivers/net/fddi drivers/net/fjes drivers/net/hyperv drivers/net/ieee802154 drivers/net/can
drivers/net/wan drivers/net/xen-netback drivers/net/vmxnet3 drivers/net/bonding drivers/net/team drivers/net/vxlan
drivers/net/wireguard drivers/net/ovpn drivers/net/ppp drivers/net/slip drivers/net/plip drivers/net/ethernet
net/atm net/can net/batman-adv net/sctp net/tipc net/ceph net/9p net/openvswitch net/sunrpc net/l2tp net/mpls
net/ieee802154 net/mac802154 net/6lowpan net/netfilter/ipvs net/key net/vmw_vsock net/hsr
fs virt
""".split()
KEEP_MODULES = """
drivers/scsi/sd_mod drivers/scsi/sr_mod drivers/scsi/sg drivers/scsi/scsi_mod drivers/scsi/scsi_common
drivers/scsi/virtio_scsi
drivers/net/ethernet/realtek drivers/net/ethernet/atheros drivers/net/ethernet/aquantia
drivers/net/ethernet/marvell/sky2 drivers/net/ethernet/marvell/skge
drivers/net/ethernet/broadcom/tg3 drivers/net/ethernet/broadcom/b44
drivers/net/ethernet/intel/e100 drivers/net/ethernet/intel/e1000 drivers/net/ethernet/intel/e1000e
drivers/net/ethernet/intel/igb drivers/net/ethernet/intel/igc
drivers/net/ethernet/jme drivers/net/ethernet/via drivers/net/ethernet/nvidia drivers/net/ethernet/sis
drivers/net/ethernet/stmicro drivers/net/ethernet/amd
drivers/media/usb/uvc drivers/media/usb/gspca drivers/media/pci/intel drivers/staging/rtl8723bs drivers/staging/media
fs/squashfs fs/overlayfs fs/isofs fs/nls fs/fat fs/exfat fs/efivarfs fs/autofs fs/fuse fs/configfs fs/pstore
fs/binfmt_misc fs/udf fs/ext4 fs/jbd2
""".split()

# Firmware, below usr/lib/firmware. Do not add a folder just because no driver
# names it: many drivers put the names together while they run. "ti", for one,
# holds the speaker files of many laptops.
DROP_FIRMWARE = {
    "Wi-Fi chips of routers and phones": """
        ath10k/WCN3990 ath10k/QCA4019 ath10k/QCA9984 ath10k/QCA9888 ath10k/QCA99X0 ath11k/IPQ* ath11k/QCN9074
        ath11k/WCN6750 ath12k/IPQ* mediatek/mt798* mediatek/mt7996 mediatek/mt7915* mediatek/mt7916* mediatek/mt7615*
        mediatek/mt7622* ti-connectivity nxp morsemicro wfx libertas mwl8k""",
    "phones, tablets and TV boxes": "mediatek/mt8* arm cnm amphion powervr meson rockchip cadence nvidia/tegra*",
    "servers, industry and TV cards": "moxa cxgb* aeonsemi airoha ueagle-atm go7007 dvb* v4l* as102*",
    "AMD data centre cards": """
        amdgpu/aldebaran* amdgpu/arcturus* amdgpu/gc_9_4_* amdgpu/gc_9_5_* amdgpu/sdma_4_4_* amdgpu/psp_13_0_6*
        amdgpu/psp_13_0_12* amdgpu/psp_13_0_14* amdgpu/vcn_4_0_3* amdgpu/vcn_5_0_1*""",
    "older NVIDIA files, the driver takes 570 first": "nvidia/*/gsp/gsp-535*",
}
# For these the driver names every file that it can use.
ONLY_NAMED = ("rtw89/rtw*.bin", "i915/*.bin")
# Something for each of these must be left: screen, Wi-Fi, Bluetooth and sound.
NEEDED = """
amdgpu/ ath10k/ ath11k/ ath12k/ brcm/brcmfmac i915/ xe/ intel/ibt- intel/sof intel/iwlwifi/ mediatek/BT_ mediatek/WIFI_
mrvl/ nvidia/ga102/gsp/gsp-570 nvidia/tu102/gsp/gsp-570 qca/ rtl_bt/ rtw88/ rtw89/ cirrus/cs35l ti/audio/tas2781/TAS2XXX TAS2XXX
""".split()

DROP_PROGRAMS = """
usr/share/locale/* usr/lib/udev/hwdb.d usr/bin/perl* usr/share/perl* usr/lib/x86_64-linux-gnu/perl* usr/bin/apt*
usr/bin/dpkg* usr/lib/apt usr/lib/dpkg usr/lib/x86_64-linux-gnu/libapt-* var/lib/dpkg var/lib/apt var/cache/*
usr/share/bash-completion
""".split()
KEEP_FONTS = re.compile(
    r"Noto(Sans|Serif)-(Regular|Bold|Italic|BoldItalic)|NotoSansMono-(Regular|Bold)|NotoSans(Arabic|Bengali|Devanagari|"
    r"Gujarati|Gurmukhi|Kannada|Malayalam|Math|Oriya|Symbols|Symbols2|Tamil|Telugu)-(Regular|Bold)")


def under(path, folders):
    """True if the module at this path is one of these, or in one of these folders."""
    path = path.split(".ko")[0]
    return any(path == folder or path.startswith(folder + "/") for folder in folders)


def modules_to_keep(paths, needs):
    """Of {module name: path below kernel/}, the names to keep, with what they need."""
    keep = {name for name, path in paths.items() if not under(path, DROP_MODULES) or under(path, KEEP_MODULES)}
    waiting = list(keep)
    while waiting:
        for other in needs.get(waiting.pop(), ()):
            if other in paths and other not in keep:
                keep.add(other)
                waiting.append(other)
    return keep


def old_intel_wifi(files, named):
    """The Intel Wi-Fi files that the driver does not pick. It takes the newest version
    that it knows, so newer ones are of no use either."""
    version = re.compile(r"(?:.*/)?(iwlwifi-.+?)-c?(\d+)\.ucode")
    known = [version.fullmatch(name) for name in named]
    known = {match[1]: int(match[2]) for match in known if match}
    chips = {}
    for name in files:
        if match := version.fullmatch(name):
            chips.setdefault(match[1], []).append((int(match[2]), name))
    drop = set()
    for chip, versions in chips.items():
        newest_known = known.get(chip, max(known.values()))
        usable = [entry for entry in versions if entry[0] <= newest_known] or versions
        drop |= {name for _, name in versions} - {max(usable)[1]}
    return drop


def matching(names, patterns):
    """The names that match a pattern or are in a folder that does. Each pattern must be of use."""
    found = set()
    for pattern in patterns:
        hits = {name for name in names if fnmatch.fnmatchcase(name, pattern) or fnmatch.fnmatchcase(name, pattern + "/*")}
        if not hits:
            sys.exit(f"trim.py: nothing matches {pattern} any more, remove or correct that rule")
        found |= hits
    return found


def lost_links(folder, drop):
    """Links outside the dropped files that would lead nowhere without them."""
    lost = {}
    for path in folder.rglob("*"):
        name = str(path.relative_to(folder))
        if path.is_symlink() and name not in drop and path.is_file():
            target = os.path.relpath(os.path.realpath(path), os.path.realpath(folder))
            if target in drop:
                lost[name] = target
    return lost


def module_details(paths):
    """What each module needs, and which firmware it names."""
    needs, firmware = {}, {}
    for name, path in paths.items():
        lines = subprocess.run(["modinfo", path], check=True, stdout=subprocess.PIPE, text=True).stdout.splitlines()
        values = [line.split(":", 1) for line in lines if ":" in line]
        needs[name] = [need.replace("-", "_") for key, value in values if key == "depends"
                       for need in value.strip().split(",") if need]
        firmware[name] = {value.strip() for key, value in values if key == "firmware"}
    return needs, firmware


def firmware_to_drop(folder, kept_names, dropped_names):
    """Below the firmware folder: names of drivers that stay, and of drivers that go."""
    names = {str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_symlink() or path.is_file()}
    drop = matching(names, " ".join(DROP_FIRMWARE.values()).split())
    drop |= (dropped_names - kept_names) & names
    for pattern in ONLY_NAMED:
        drop |= matching(names, [pattern]) - kept_names
    drop |= old_intel_wifi({name for name in names if "iwlwifi-" in name and not (folder / name).is_symlink()}, kept_names)
    for name, target in lost_links(folder, drop).items():
        # Second names of files that go for a good reason: Intel's older versions,
        # and files that only dropped drivers use.
        if "iwlwifi-" not in name and target.split("/")[0] not in ("libertas", "go7007"):
            sys.exit(f"trim.py: {name} points to {target}, which a rule would remove")
        drop.add(name)
    left = names - drop
    for start in NEEDED:
        if not any(name.startswith(start) for name in left):
            sys.exit(f"trim.py: no firmware for {start} is left")
    return drop


def size(root):
    return int(subprocess.check_output(["du", "-sb", root]).split()[0]) / 1e6


def main(root, startup):
    before = size(root)
    versions = list((root / "usr/lib/modules").iterdir())
    if len(versions) != 1:
        sys.exit("trim.py: expected exactly one kernel")
    kernel = versions[0] / "kernel"
    paths = {path.name.split(".ko")[0].replace("-", "_"): path for path in kernel.rglob("*.ko*")}
    places = {name: str(path.relative_to(kernel)) for name, path in paths.items()}
    for rule in DROP_MODULES + KEEP_MODULES:
        if not any(under(place, [rule]) for place in places.values()):
            sys.exit(f"trim.py: no driver at {rule} any more, remove or correct that rule")
    needs, firmware = module_details(paths)
    keep = modules_to_keep(places, needs)
    kept_names = set().union(*(firmware[name] for name in keep))
    dropped_names = set().union(*(firmware[name] for name in paths.keys() - keep))

    folder = root / "usr/lib/firmware"
    drop = firmware_to_drop(folder, kept_names, dropped_names)
    for name in drop:
        (folder / name).unlink()
    for name in paths.keys() - keep:
        paths[name].unlink()
    print(f"trim.py: dropped {len(paths) - len(keep)} of {len(paths)} drivers and {len(drop)} firmware files")

    # Unpacked, so that the image is packed once and not twice.
    packed = list(kernel.rglob("*.ko.xz"))
    for start in range(0, len(packed), 100):
        subprocess.run(["xz", "-d", *packed[start:start + 100]], check=True)
    subprocess.run(["depmod", "-b", root, versions[0].name], check=True)

    for pattern in DROP_PROGRAMS:
        found = list(root.glob(pattern))
        if not found:
            sys.exit(f"trim.py: nothing matches {pattern} any more, remove or correct that rule")
        for path in found:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
    for path in (root / "usr/share/fonts/truetype/noto").iterdir():
        if not KEEP_FONTS.fullmatch(path.stem):
            path.unlink()

    lines = [re.sub(r"\.ko\.xz$", ".ko", line) for line in startup.read_text(encoding="utf-8").splitlines()]
    gone = [line for line in lines if not (root / line).exists()]
    if gone:
        sys.exit("trim.py: needed at every start, but gone: " + " ".join(gone))
    startup.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"trim.py: {before:.0f} MB before, {size(root):.0f} MB now, not packed")


if __name__ == "__main__":
    main(pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]))
