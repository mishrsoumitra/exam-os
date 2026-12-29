# Exam OS

A USB stick image that starts a PC straight into one full-screen exam. There is no desktop, no terminal and no login. It is built from Debian 13 packages only and never touches the PC's own disk.

It is meant for supervised halls: students bring laptops, you write and hand out the sticks, and an invigilator is present.

**Status:** second version, tested in a virtual machine only. It has not been started on a real laptop yet.

## Build it

You need an x86-64 Ubuntu 24.04 or newer machine, about 10 GB free, and 5 to 10 minutes.

```
sudo apt install mmdebstrap squashfs-tools xorriso mtools sbsigntool debian-archive-keyring cpio zstd xz-utils kmod
cp exam.example.conf exam.conf    # then edit exam.conf
sudo ./build.sh
```

The result is `out/exam-os.iso` (about 570 MB). After changing only `exam.conf`, run `sudo ./build.sh iso`, which takes seconds.

Every package comes from a dated copy of the Debian archive (`snapshot` in `build.sh`), so the same scripts give the same image. Move that date forward before each exam season to pick up security fixes, then test again.

## Settings

**This repository is public.** Git ignores `exam.conf`, the ISO, and app files in `apps/`. Never commit a real address, hostname or Wi-Fi password.

Everything is preset in `exam.conf`: the exam address, allowed hosts, exam and proctor app, Wi-Fi, keyboard layout, zoom, and whether virtual machines are refused. **`EXAM_URL` is a placeholder (`https://example.com/`). Set it before use.**

## The student's details

The image is the same on every stick. The burning app writes each student's details to the stick itself, outside the image, so the image's signature still holds. Nothing is asked at start: no user, password, language or network.

Name the details that the test address needs in `exam.conf`:

```
EXAM_URL=https://exam.example.org/start?student={student_id}
```

- Any detail on the stick can be named. It is percent-encoded and can only be used after the host part.
- If a named detail is missing or the block is damaged, the student sees a message to call the invigilator, and no exam opens.
- If the address names none, it opens as it is, also from a stick without a student.
- Apps from the `apps` folder can read the checked details in `/run/exam/student.json`.

**These details are not proof of identity.** Anyone holding the stick can read and change them. They cannot change the exam address, the allowed hosts, the apps or the lockdown, but they can name another student. The student proves who they are by signing in on the exam page or app.

To save typing, the address can carry the student's email if the sign-in page accepts one, for example `?email={email}`. Never put a password or sign-in token on a stick. The sign-in server must be the host in `EXAM_URL` or be listed in `ALLOWED_HOSTS`. The browser forgets everything when the PC is switched off.

Format, for the burning app: the last 1,048,576 bytes of the disk, counted from its size rounded down to a multiple of 4096. The first line is `EXAM-STUDENT 1`, the second the length of the JSON in bytes, the third the SHA-256 of the JSON in lower-case hex. Then comes the JSON, one flat object of strings with at least `student_id`, then zero bytes. All zeros means no student. `student-details` lists the exact limits.

## Allowed hosts

Only the host in `EXAM_URL` and the names in `ALLOWED_HOSTS` can be reached, by every program the student's session runs. Every other name fails to look up, and every other address is refused by the firewall. List every host the apps need, including sign-in, storage, fonts and video, or those parts will fail.

- Allowing `example.org` also lets apps look up its subdomains. The built-in browser is stricter: it only opens exact names, or subdomains if you write `*.example.org`.
- If an allowed host shares its address with other sites, as large content networks do, the firewall alone cannot tell them apart. Those sites still cannot be looked up by name.
- The system clock may also contact `debian.pool.ntp.org`.

## Put it on a USB stick

This erases the stick. In Rufus on Windows, pick the ISO and choose "DD image" mode. balenaEtcher also works. The student then opens the PC's one-time boot menu (often F12, F9, F10 or Esc) and picks the stick. No software can skip that step on someone else's PC.

## Adding the exam and proctor apps

1. Put the app's `.deb` file in `apps/`.
2. Add `apps/NAME.launch`, a small script that starts it, for example `exec /opt/myapp/myapp`.
3. In `exam.conf`, set `EXAM_APP` to the app shown on screen and `PROCTOR_APP` to the one that runs beside it. Then run a full build. The build stops if either app is not in `apps/`.

With both set, they open by themselves at every start.

The proctor app is started again within a few seconds if it stops. The exam does not open if the proctor app is missing from the stick, but it does stay open while a stopped proctor app restarts. Only one window shows at a time, so a proctor app with its own window would cover the exam or be covered by it.

An app can start before the network is up, so it must retry its first connection. If it closes or crashes it is started again after a second. It must not ask for full screen before its window first appears, because that crashes the display program (`cage` 0.2.1). It fills the screen anyway. The student account can only reach web ports (80, 443, and the port in `EXAM_URL`) on allowed hosts. An app that uses other ports, such as video calls, needs a change in `overlay/etc/nftables.conf`.

## Hardware check

At every start, once the exam page is on screen, `hardware-check` tests the laptop. It starts only after the page is drawn, so it takes nothing from the 5 seconds. If the page cannot be reached, it starts then. With an app from the `apps` folder, it starts 10 seconds after the app.

| Device | What is tested |
|---|---|
| Display | The screen runs on the graphics chip's own driver |
| Wi-Fi | The adapter switches on, and has joined the network in `exam.conf` (not needed if a cable is in use) |
| Bluetooth | The adapter switches on, has an address, and supports Bluetooth Low Energy. It is then switched off again |
| Camera | It delivers a picture. The picture is thrown away. The camera light can blink |
| Microphone | One second can be recorded. The recording is thrown away |
| Speakers | They accept sound. The test plays silence, so nobody has heard them |

If all is well, nothing is shown. Otherwise a message names each problem and what to do, and says whether the device is missing, switched off, or found but not working. It is only reported after about 20 seconds of trying, because some drivers load late. In the browser the message sits above the page and typing goes on. With an app from the `apps` folder, it covers the app until it is closed. The log has a line for every device: `journalctl -u exam-hardware`.

`CHECK_HARDWARE` in `exam.conf` lists what to test.

**An app that uses the camera must try again if the camera is busy.** The check holds it for a second or two shortly after the start.

**Bluetooth connections are blocked.** The image has no pairing software, and the student account cannot switch the adapter on. Detecting hall devices would need one more part, which is not built: a small system service that listens for their signals, or sends the student's, and passes the result to the app.

## Tests

Every pull request runs all of these on GitHub:

| Test | What makes it fail |
|---|---|
| **Boots fast** (critical), `test/boot_time.py` | Any of 3 starts takes more than 5 seconds |
| Lockdown, `test/lockdown_test.py`, with Secure Boot and with old-style BIOS | Any escape works: 20 shortcuts, leaving the exam site, internal disk, unlisted hosts, admin rights, login prompts, first-start questions |
| No exam without a student | The exam opens from a stick without the details its address names |
| Hardware check, `test/hardware_test.py`, with the kernel's pretend devices | A working, missing or broken device is reported wrongly, the check starts before the exam page, the message disturbs typing, or an app has no sound |
| Small image | The image is over 600 MB |
| Virtual machine refusal | The image opens the exam in a virtual machine |
| Unit tests, `test/unit_test.py` | Settings, page rules, proctor restart, shipped defaults or the choice of drivers change behaviour |

To run them on a Linux PC with `/dev/kvm`:

```
sudo apt install qemu-system-x86 ovmf dosfstools
python3 -m unittest discover -v -s test -p unit_test.py
sudo OUT_DIR=/tmp/exam-test EXAM_CONF=test/exam.conf ./build.sh iso
python3 test/boot_time.py /tmp/exam-test/exam-os.iso /tmp/results/boot
python3 test/lockdown_test.py /tmp/exam-test/exam-os.iso /tmp/results/lockdown
sudo OUT_DIR=/tmp/hardware-test EXAM_CONF=test/hardware.conf ./build.sh iso
python3 test/hardware_test.py /tmp/hardware-test/exam-os.iso /tmp/results/hardware problems
```

### What the 5 seconds cover

The clock starts when the PC's firmware hands over to our boot loader, and stops when the exam page has been drawn. The firmware's own time comes before that. It is shown, but not counted, because nothing on the stick can change it. The page comes from a server on the test computer, so internet delay is not included.

A pass in a virtual machine does not prove a real laptop with a real stick. Time those too:

1. Get an image that shows its times. Either open the Test workflow on the Actions page, choose "Run workflow", and download `exam-os-trial.iso` from the finished run (it opens example.com and needs a network cable). Or set `SHOW_BOOT_TIME=yes` in `exam.conf` and run `sudo ./build.sh iso`, which can also use the preset Wi-Fi. Start a laptop from the stick.
2. The times appear at the bottom of the exam page.
3. Add a line with them to `test/real-laptops.csv`. The unit tests fail if any recorded laptop is over 5 seconds, and warn while the file is empty.

Some PCs do not report their firmware and boot loader times. Time those with a stopwatch.

## Start-up time

About 205 MB is read from the stick before the exam page shows. By arithmetic alone that is about 2 seconds at 100 MB/s and about 7 seconds at 30 MB/s, which is typical of a USB 2 stick. So a slow stick cannot meet the 5 second limit, whatever the laptop. Joining Wi-Fi comes on top.

`delay_use=100ms` in `early/init` shortens a 1 second wait that Linux normally adds for USB sticks. Some slow sticks may need the full second. If a stick fails to start, raise that number and rebuild.

## What is left out to keep it small

`trim.py` removes what no student laptop should need. That takes the image from about 817 MB to about 568 MB:

- **Drivers:** server network cards, RAID and data centre storage, InfiniBand, industrial cards, TV tuners, and disk file systems that the exam never opens.
- **Firmware:** Wi-Fi chips of routers and phones, ARM tablets and TV boxes, AMD data centre cards, and older copies of Intel, Realtek and NVIDIA files that the drivers no longer pick.
- **The rest:** translations, the package tools, and fonts of rare scripts. Latin, Greek, Cyrillic, Arabic and the main Indian scripts stay. Chinese, Japanese and Korean fonts were never included.

Everything known to be in laptops stays. The choice comes from the drivers' own lists and from knowing which chips laptops use, not from trying real laptops. If a device works with plain Debian but not here, look in `trim.py` first. The build stops if a rule no longer matches anything, if a file that is still pointed to would go, or if nothing is left for a kind of screen, Wi-Fi, Bluetooth or sound chip.

## Known limits

**Cheating protection**
- Secure Boot checks the boot loader and the kernel. It does **not** check `grub.cfg`, the start-up file, the system image or `exam.conf`. Anyone who has a stick for a while can alter those on another computer. Hand sticks out at the door, collect them afterwards, and have invigilators check that each laptop starts from yours. The exam server cannot tell by itself that a visitor is running this image.
- The virtual machine check is a deterrent and can be defeated.
- Nothing here watches the student or the room, and a phone is out of its reach.

**Hardware**
- 64-bit Intel and AMD PCs only. No Windows-on-ARM laptops and no Apple Silicon Macs.
- Drivers are what Debian's kernel and the firmware in `packages.txt` include, less what `trim.py` removes. Both come from Debian's backports, which are newer but get security fixes on a best-effort basis (`newer-drivers.pref`). NVIDIA cards use the open driver. A few Wi-Fi chips that need separately built drivers will not work. This is broad, but not the same as Windows.
- The boot loader is signed with Microsoft's 2011 and 2023 certificates, so PCs that trust either can start it with Secure Boot on. Some PCs need "allow Microsoft third-party CA" switched on.
- Changing Secure Boot or boot settings can make Windows ask for a BitLocker recovery key. Students should have theirs before exam day.

**Features**
- Wi-Fi works only for the one network in `exam.conf`. There is no on-screen network picker, and no company-style (802.1X) or hotel-style login. Wi-Fi has not been tested at all.
- Camera, microphone, sound, file upload, downloads and printing are off in the built-in browser. Apps from the `apps` folder can use the camera, microphone and speakers.
- The hardware check has only met pretend devices. No real camera, Wi-Fi, Bluetooth adapter, microphone or speaker has been tested yet.
- Some recent Intel laptops have a camera behind an image processor (IPU6 or newer) that this system cannot use. The check says so.
- A Wi-Fi adapter on USB without a driver is reported as missing, because nothing tells it apart from other USB devices.
- The built-in browser uses WebKit (Safari's engine), not Chrome. Test your exam site in it.
- Power button shuts down. There is no other way out.

## Why these parts

- Debian 13, because it started as fast as Ubuntu 26.04 in our tests, its image is smaller, and its boot loader is also signed with Microsoft's newer certificate.
- Our own small first stage (`early/init`), because the usual ones look at every device first and are slower.
- `cage`, a display program that shows exactly one app and ignores console switching unless told otherwise.
- A small WebKitGTK browser, because it shows one page and nothing else.
