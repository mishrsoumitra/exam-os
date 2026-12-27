#!/usr/bin/env python3
"""Boots the ISO in QEMU as a USB stick and records what happens.

usage: boot-test.py ISO WORKDIR [--bios] [--plain] [--seconds N]
  --bios   legacy BIOS instead of UEFI with Secure Boot
  --plain  do not inject the guest checks (tests a completely untouched boot)
"""
import argparse
import base64
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import time

here = pathlib.Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("iso")
parser.add_argument("work", type=pathlib.Path)
parser.add_argument("--bios", action="store_true")
parser.add_argument("--plain", action="store_true")
parser.add_argument("--cpu", default="max", help="emulated processor when there is no KVM")
parser.add_argument("--port", type=int, default=8000, help="port of the test web server on this computer")
parser.add_argument("--seconds", type=int, default=420)
args = parser.parse_args()
work = args.work
work.mkdir(parents=True)

GUEST = f"""
import subprocess, time, urllib.request
host = "http://10.0.2.2:{args.port}/"
while True:
    try:
        script = urllib.request.urlopen(host + "guest-checks.sh", timeout=5).read()
        break
    except OSError:
        time.sleep(2)
time.sleep(20)
checks = subprocess.run(["bash"], input=script, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
urllib.request.urlopen(host + "checks.txt", data=checks)
journal = subprocess.run(["journalctl", "-b", "--no-pager", "-o", "short-monotonic"], stdout=subprocess.PIPE).stdout
urllib.request.urlopen(host + "journal.txt", data=journal)
"""
UNIT = f"""[Unit]
After=exam-kiosk.service
[Service]
Type=exec
ExecStart=/usr/bin/python3 -c "import base64; exec(base64.b64decode('{base64.b64encode(GUEST.encode()).decode()}'))"
"""


def credential(name, text):
    data = base64.b64encode(text.encode()).decode()
    return ["-smbios", f"type=11,value=io.systemd.credential.binary:{name}={data}"]


# A stand-in for the PC's own Windows disk: it must stay unmounted.
subprocess.run(["truncate", "-s", "64M", work / "internal.img"], check=True)
subprocess.run(["mkfs.vfat", "-n", "WINDOWS", work / "internal.img"], check=True, stdout=subprocess.DEVNULL)

kvm = os.access("/dev/kvm", os.R_OK | os.W_OK)
command = ["qemu-system-x86_64", "-m", "4096", "-smp", "4", "-display", "none", "-vga", "std",
           "-accel", "kvm" if kvm else "tcg,thread=multi", "-cpu", "host" if kvm else args.cpu,
           "-machine", "q35" if args.bios else "q35,smm=on",
           "-device", "qemu-xhci", "-device", "usb-kbd", "-device", "usb-tablet",
           "-drive", f"if=none,id=stick,format=raw,readonly=on,file={args.iso}",
           "-device", "usb-storage,drive=stick,bootindex=1,removable=on",
           "-drive", f"if=virtio,format=raw,file={work / 'internal.img'}",
           "-nic", "user,model=e1000e",
           "-serial", f"file:{work / 'serial.log'}",
           "-qmp", f"unix:{work / 'qmp'},server=on,wait=off"]
if not args.bios:
    shutil.copy("/usr/share/OVMF/OVMF_VARS_4M.ms.fd", work / "vars.fd")
    command += ["-global", "driver=cfi.pflash01,property=secure,value=on",
                "-drive", "if=pflash,format=raw,unit=0,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.ms.fd",
                "-drive", f"if=pflash,format=raw,unit=1,file={work / 'vars.fd'}"]
if not args.plain:
    command += credential("systemd.extra-unit.exam-checks.service", UNIT)
    command += credential("systemd.unit-dropin.multi-user.target", "[Unit]\nWants=exam-checks.service\n")

server = subprocess.Popen([sys.executable, here / "server.py", work, str(args.port)])
start = time.time()
qemu = subprocess.Popen(command)
try:
    while not (work / "qmp").exists():
        time.sleep(0.2)
        if qemu.poll() is not None:
            sys.exit("QEMU did not start")
    monitor = socket.socket(socket.AF_UNIX)
    monitor.connect(str(work / "qmp"))
    stream = monitor.makefile("rw")
    stream.readline()

    def qmp(name, **arguments):
        stream.write(json.dumps({"execute": name, "arguments": arguments}) + "\n")
        stream.flush()
        while True:
            reply = json.loads(stream.readline())
            if "return" in reply or "error" in reply:
                return reply

    def shot(name):
        qmp("screendump", filename=str(work / f"{name}.png"), format="png")

    def keys(*names):
        qmp("send-key", keys=[{"type": "qcode", "data": n} for n in names], **{"hold-time": 200})
        time.sleep(1.5)

    def reported(text):
        log = work / "server.log"
        return log.exists() and text in log.read_text()

    def wait_for(text, limit):
        while time.time() - start < limit:
            if reported(text):
                return True
            time.sleep(1)
            if int(time.time() - start) % 20 == 0:
                shot("latest")
        return False

    def stick_megabytes():
        for device in qmp("query-blockstats")["return"]:
            if device.get("device") == "stick":
                return device["stats"]["rd_bytes"] / 1e6
        return 0.0

    qmp("qmp_capabilities")
    print("acceleration:", "KVM" if kvm else "none (software emulation, much slower than a PC)")
    if wait_for("page loaded", args.seconds):
        print(f"exam page loaded {time.time() - start:.0f}s after power on, "
              f"{stick_megabytes():.0f} MB read from the stick (firmware and GRUB included)")
    if not wait_for("still on", args.seconds):
        shot("timeout")
        sys.exit(f"FAIL: the exam page did not finish its checks in {args.seconds}s, see {work}")
    print(f"exam page finished its checks {time.time() - start:.0f}s after power on")
    shot("exam")
    keys("a")
    print("keyboard reaches the exam page:", wait_for("typed a", time.time() - start + 15))
    # Try the usual ways out of a kiosk, then prove the page still has the keyboard.
    for combo in (("ctrl", "alt", "f2"), ("ctrl", "alt", "f3"), ("alt", "f2"), ("alt", "f4"),
                  ("alt", "tab"), ("ctrl", "alt", "delete"), ("ctrl", "alt", "backspace"),
                  ("ctrl", "shift", "i"), ("ctrl", "shift", "d"), ("f12",), ("ctrl", "q"), ("ctrl", "w"),
                  ("ctrl", "n"), ("ctrl", "t"), ("ctrl", "l"), ("ctrl", "o"), ("ctrl", "p"),
                  ("meta_l",), ("alt", "sysrq", "b"), ("esc",)):
        keys(*combo)
    shot("after-escape-keys")
    # Click the answer box (as a student would) and type again.
    qmp("input-send-event", events=[{"type": "abs", "data": {"axis": "x", "value": 0x4000}},
                                    {"type": "abs", "data": {"axis": "y", "value": 0x2900}}])
    for down in (True, False):
        qmp("input-send-event", events=[{"type": "btn", "data": {"button": "left", "down": down}}])
        time.sleep(0.5)
    keys("b")
    print("mouse and keyboard still work after the shortcuts:",
          wait_for("typed ab", time.time() - start + 15) or wait_for("typed ba", time.time() - start + 1))
    if not args.plain:
        print("guest checks returned:", wait_for("saved /journal.txt", args.seconds + 200))
    shot("end")
    print((work / "server.log").read_text())
finally:
    qemu.kill()
    server.kill()
