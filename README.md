# Exam OS

A USB stick image that starts a PC straight into one full-screen exam. There is no desktop, no terminal and no login. It is built from Ubuntu 26.04 LTS packages only and never touches the PC's own disk.

It is meant for supervised halls: students bring laptops, you write and hand out the sticks, and an invigilator is present.

**Status:** second version, tested in a virtual machine only. It has not been started on a real laptop yet.

## Build it

You need an x86-64 Ubuntu 24.04 or newer machine, about 10 GB free, and 5 to 10 minutes.

```
sudo apt install mmdebstrap squashfs-tools xorriso mtools sbsigntool ubuntu-keyring
sudo ./build.sh
```

The result is `out/exam-os.iso` (about 1.2 GB). After changing only `exam.conf`, run `sudo ./build.sh iso`, which takes seconds.

Every package comes from a dated copy of the Ubuntu archive (`snapshot` in `build.sh`), so the same scripts give the same image. Move that date forward before each exam season to pick up security fixes, then test again.

## Settings

Everything is preset in `exam.conf`: the exam address, allowed hosts, exam and proctor app, Wi-Fi, keyboard layout, zoom, and whether virtual machines are refused. **`EXAM_URL` is a placeholder (`https://example.com/`). Set it before use.**

## Allowed hosts

Only the host in `EXAM_URL` and the names in `ALLOWED_HOSTS` can be reached, by every program the student's session runs. Every other name fails to look up, and every other address is refused by the firewall. List every host the apps need, including sign-in, storage, fonts and video, or those parts will fail.

- Allowing `example.org` also lets apps look up its subdomains. The built-in browser is stricter: it only opens exact names, or subdomains if you write `*.example.org`.
- If an allowed host shares its address with other sites, as large content networks do, the firewall alone cannot tell them apart. Those sites still cannot be looked up by name.
- The system clock may also contact `ntp.ubuntu.com`.

## Put it on a USB stick

This erases the stick. In Rufus on Windows, pick the ISO and choose "DD image" mode. balenaEtcher also works. The student then opens the PC's one-time boot menu (often F12, F9, F10 or Esc) and picks the stick. No software can skip that step on someone else's PC.

## Adding the exam and proctor apps

1. Put the app's `.deb` file in `apps/`.
2. Add `apps/NAME.launch`, a small script that starts it, for example `exec /opt/myapp/myapp`.
3. In `exam.conf`, set `EXAM_APP` to the app shown on screen and `PROCTOR_APP` to the one that runs beside it. Then run a full build.

The proctor app is started again within a few seconds if it stops. The exam does not open if the proctor app is missing from the stick, but it does stay open while a stopped proctor app restarts. Only one window shows at a time, so a proctor app with its own window would cover the exam or be covered by it.

An app can start before the network is up, so it must retry its first connection. If it closes or crashes it is started again after a second. It must not ask for full screen before its window first appears, because that crashes the display program (`cage` 0.2.1). It fills the screen anyway. The student account can only reach web ports (80, 443, and the port in `EXAM_URL`) on allowed hosts. An app that uses other ports, such as video calls, needs a change in `overlay/etc/nftables.conf`.

## Test it

```
sudo apt install qemu-system-x86 ovmf dosfstools
mkdir -p /tmp/t && sudo BUILD_DIR=$PWD/build OUT_DIR=/tmp/t EXAM_CONF=$PWD/test/exam.conf ./build.sh iso
python3 test/boot-test.py /tmp/t/exam-os.iso /tmp/result          # UEFI with Secure Boot
python3 test/boot-test.py /tmp/t/exam-os.iso /tmp/result2 --bios  # old-style BIOS
```

Results on 27 December 2026 in QEMU 8.2, with software emulation (no KVM):

| Check | Result |
|---|---|
| Starts with UEFI and Secure Boot on; kernel lockdown active | Pass |
| Starts with old-style BIOS | Pass |
| Two builds from scratch give the same ISO, byte for byte (checked on the first version) | Pass |
| Page cannot leave the exam host (other host, local file, data page, pop-up) | Pass |
| 20 shortcuts (Ctrl+Alt+F2, Alt+F4, Alt+Tab, Ctrl+Alt+Del, F12 and so on) leave the exam on screen and usable | Pass |
| Internal disk is not mounted, and the student account cannot mount or read it | Pass |
| Student account cannot reach an open non-web port that root can reach | Pass |
| Student account cannot reach a host that is not listed, by name or by address, while root can | Pass |
| Student account can reach a listed host, and cannot use the unfiltered resolver or change the firewall | Pass |
| A stand-in proctor app runs beside the exam and is restarted each time it stops | Pass |
| Boot menu editor asks for a login that does not exist (checked on the first version) | Pass |
| Image refuses to open the exam in a virtual machine | Pass |
| A stand-in `.deb` app opens full screen from the `apps` folder (checked on the first version) | Pass |
| Real laptop, real USB stick, Wi-Fi, 3D graphics, touchscreen, sound, real exam site | **Not tested** |

The virtual machine test page needs `BLOCK_VM=no`, which `test/exam.conf` sets. The start-up time inside the emulator was 64 to 86 seconds, and it varied with how busy the test computer was.

## Start-up time

Five seconds from power on is not a safe promise on students' own laptops and sticks:

- The PC's own firmware runs first, often for several seconds, and nothing on the stick can shorten it.
- About 205 MB is read from the stick before the exam page shows. By arithmetic alone that is about 2 seconds at 100 MB/s and about 7 seconds at 30 MB/s, which is typical of a USB 2 stick.
- Joining Wi-Fi and loading the exam page come on top.

Real numbers need a real laptop and a few real sticks. The virtual machine used here emulates the processor in software, so its times say nothing about a laptop. They are only useful for comparing one version with the next.

`usb-storage.delay_use=100ms` in `grub.cfg` shortens a 1 second wait that Linux normally adds for USB sticks. Some slow sticks may need the full second. If a stick fails to start, remove that setting and rebuild.

## Known limits

**Cheating protection**
- Secure Boot checks the boot loader and the kernel. It does **not** check `grub.cfg`, the start-up file, the system image or `exam.conf`. Anyone who has a stick for a while can alter those on another computer. Hand sticks out at the door, collect them afterwards, and have invigilators check that each laptop starts from yours. The exam server cannot tell by itself that a visitor is running this image.
- The virtual machine check is a deterrent and can be defeated.
- Nothing here watches the student or the room, and a phone is out of its reach.

**Hardware**
- 64-bit Intel and AMD PCs only. No Windows-on-ARM laptops and no Apple Silicon Macs.
- Drivers are what Ubuntu's kernel and firmware packages include. NVIDIA cards use the open driver. A few Wi-Fi chips that need separately built drivers will not work. This is broad, but not the same as Windows.
- The Secure Boot signature uses Microsoft's 2011 certificate, like Ubuntu 26.04's own media. A new PC that trusts only the 2023 certificate will refuse it until Ubuntu ships a newer one. Some PCs also need "allow Microsoft third-party CA" switched on.
- Changing Secure Boot or boot settings can make Windows ask for a BitLocker recovery key. Students should have theirs before exam day.

**Features**
- Wi-Fi works only for the one network in `exam.conf`. There is no on-screen network picker, and no company-style (802.1X) or hotel-style login. Wi-Fi has not been tested at all.
- Camera, microphone, file upload, downloads and printing are off in the browser. Sound is not set up.
- The built-in browser uses WebKit (Safari's engine), not Chrome. Test your exam site in it.
- Power button shuts down. There is no other way out.

## Why these parts

- `dracut` live start, Ubuntu 26.04's default start-up system. Ubuntu's `casper` live system was avoided because it depends on `sudo`.
- `cage`, a display program that shows exactly one app and ignores console switching unless told otherwise.
- A small WebKitGTK browser, because Ubuntu offers Firefox and Chromium only as snaps, which are not covered by the dated archive.
