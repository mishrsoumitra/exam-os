"""Starts the exam ISO in QEMU as a USB stick and collects what it reports."""
import base64
import hashlib
import json
import os
import pathlib
import shutil
import socket
import subprocess
import sys
import threading
import time

# As the burning app writes it. The name has characters that need care in a web address.
STUDENT = {"student_id": "S-0001", "name": "Zoë & Co=1", "hall": "Example"}
HERE = pathlib.Path(__file__).resolve().parent
OVMF = "/usr/share/OVMF"
GUEST = """
import os, subprocess, time, urllib.request
host = "http://10.0.2.2:8000/"
def run(*command):
    try:
        return subprocess.run(command, stdout=subprocess.PIPE).stdout
    except FileNotFoundError:
        return b"(no " + command[0].encode() + b")\\n"
def journal():
    if os.path.exists("/run/log/exam.log"):  # the Alpine experiment has no systemd
        return b"".join(open(name, "rb").read() for name in ("/run/log/exam.log", "/run/log/messages"))
    return run("journalctl", "-b", "--no-pager", "-o", "short-monotonic")
for _ in range(300):
    if b"exam page shown" in journal() or b"exam not opened" in journal():
        break
    time.sleep(2)
def send(name, data):
    urllib.request.urlopen(host + name, data=data)
send("uptime.txt", str(time.clock_gettime(time.CLOCK_BOOTTIME)).encode())
send("analyze.txt", run("systemd-analyze", "time"))
if CHECKS:
    script = urllib.request.urlopen(host + CHECKS).read()
    send("checks.txt", subprocess.run(["bash"], input=script, stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout)
send("dmesg.txt", subprocess.run(["dmesg"], stdout=subprocess.PIPE).stdout)
send("journal.txt", journal())
"""


def have_kvm():
    return os.access("/dev/kvm", os.R_OK | os.W_OK)


def credential(name, text):
    data = base64.b64encode(text.encode()).decode()
    return ["-smbios", f"type=11,value=io.systemd.credential.binary:{name}={data}"]


def student_block(details):
    """The bytes the burning app writes at the start of the stick's last megabyte."""
    if not details:
        return bytes(65536)
    data = json.dumps(details, ensure_ascii=False).encode()
    head = f"EXAM-STUDENT 1\n{len(data)}\n{hashlib.sha256(data).hexdigest()}\n"
    return (head.encode() + data).ljust(65536, b"\0")


class Machine:
    """One start of the ISO. The image itself is not changed: the reporter is
    handed to it by QEMU, sleeps until the start is over, then sends results.

    `checks` is the script from this folder to run then, or True for guest-checks.sh. `devices` are more QEMU
    options. `prepare` is Python code that runs as root in the image before the
    exam opens, to set up pretend devices."""

    def __init__(self, iso, work, bios=False, checks=True, cpus=4, student=STUDENT,
                 devices=(), prepare=""):
        self.work = pathlib.Path(work)
        self.work.mkdir(parents=True)
        self.firmware_done = None
        self.stick = self.work / "stick.img"
        shutil.copy(iso, self.stick)
        with open(self.stick, "r+b") as stick:
            stick.truncate((stick.seek(0, os.SEEK_END) // 2**20 + 64) * 2**20)
            stick.seek(-2**20, os.SEEK_END)
            stick.write(student_block(student))
        disk = self.work / "internal.img"
        subprocess.run(["truncate", "-s", "64M", disk], check=True)
        subprocess.run(["mkfs.vfat", "-n", "WINDOWS", disk], check=True, stdout=subprocess.DEVNULL)
        kvm = have_kvm()
        command = ["qemu-system-x86_64", "-m", "4096", "-smp", str(cpus), "-display", "none", "-vga", "std",
                   "-accel", "kvm" if kvm else "tcg,thread=multi", "-cpu", "host" if kvm else "max",
                   "-machine", "q35" if bios else "q35,smm=on",
                   "-device", "qemu-xhci", "-device", "usb-kbd", "-device", "usb-tablet",
                   "-drive", f"if=none,id=stick,format=raw,readonly=on,file={self.stick}",
                   "-device", "usb-storage,drive=stick,bootindex=1,removable=on",
                   "-drive", f"if=virtio,format=raw,file={disk}",
                   "-nic", "user,model=e1000e",
                   "-serial", f"file:{self.work / 'serial.log'}",
                   "-qmp", f"unix:{self.work / 'qmp'},server=on,wait=off"]
        if not bios:
            shutil.copy(f"{OVMF}/OVMF_VARS_4M.ms.fd", self.work / "vars.fd")
            command += ["-global", "driver=cfi.pflash01,property=secure,value=on",
                        "-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={OVMF}/OVMF_CODE_4M.ms.fd",
                        "-drive", f"if=pflash,format=raw,unit=1,file={self.work / 'vars.fd'}"]
        if checks is True:
            checks = "guest-checks.sh"
        code = base64.b64encode(GUEST.replace("CHECKS", repr(checks)).encode()).decode()
        unit = ("[Unit]\nAfter=exam-kiosk.service\n[Service]\nType=exec\nExecStartPre=/usr/bin/sleep 15\n"
                "TimeoutStartSec=infinity\n"
                f"ExecStart=/usr/bin/python3 -c \"import base64; exec(base64.b64decode('{code}'))\"\n")
        command += credential("systemd.extra-unit.exam-report.service", unit)
        code = base64.b64encode(b"import time\ntime.sleep(15)\n" + base64.b64decode(code)).decode()
        command += ["-smbios", f"type=11,value=exam-test.report={code}"]
        wanted = "exam-report.service"
        if prepare:
            code = base64.b64encode(prepare.encode()).decode()
            command += credential("systemd.extra-unit.exam-prepare.service",
                                  "[Unit]\nAfter=exam-config.service\nBefore=exam-kiosk.service\n"
                                  "[Service]\nType=notify\nNotifyAccess=all\n"
                                  f"ExecStart=/usr/bin/python3 -c \"import base64; exec(base64.b64decode('{code}'))\"\n")
            command += ["-smbios", f"type=11,value=exam-test.prepare={code}"]
            wanted += " exam-prepare.service"
        command += credential("systemd.unit-dropin.multi-user.target", f"[Unit]\nWants={wanted}\n")
        command += devices

        self.server = subprocess.Popen([sys.executable, HERE / "server.py", self.work])
        time.sleep(1)
        self.start = time.time()
        self.qemu = subprocess.Popen(command)
        threading.Thread(target=self._watch_firmware, daemon=True).start()
        while not (self.work / "qmp").exists():
            time.sleep(0.1)
            if self.qemu.poll() is not None:
                raise RuntimeError("QEMU did not start")
        monitor = socket.socket(socket.AF_UNIX)
        monitor.connect(str(self.work / "qmp"))
        self.stream = monitor.makefile("rw")
        self.stream.readline()
        self.qmp("qmp_capabilities")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.qemu.poll() is None:
            self.screenshot("last")
        self.qemu.kill()
        self.server.kill()
        self.qemu.wait()
        self.server.wait()
        self.stick.unlink()

    def _watch_firmware(self):
        # The firmware announces on the serial port that it starts our boot loader.
        log = self.work / "serial.log"
        while self.qemu.poll() is None:
            if log.exists() and b"starting Boot" in log.read_bytes():
                self.firmware_done = time.time()
                return
            time.sleep(0.01)

    def qmp(self, name, **arguments):
        self.stream.write(json.dumps({"execute": name, "arguments": arguments}) + "\n")
        self.stream.flush()
        while True:
            reply = json.loads(self.stream.readline())
            if "return" in reply or "error" in reply:
                return reply

    def screenshot(self, name):
        self.qmp("screendump", filename=str(self.work / f"{name}.png"), format="png")

    def keys(self, *names, pause=0.5):
        self.qmp("send-key", keys=[{"type": "qcode", "data": n} for n in names], **{"hold-time": 100})
        time.sleep(pause)

    def click(self, x, y):
        """Clicks at a position given as fractions of the screen."""
        self.qmp("input-send-event", events=[{"type": "abs", "data": {"axis": axis, "value": int(at * 0x7FFF)}}
                                             for axis, at in (("x", x), ("y", y))])
        for down in (True, False):
            self.qmp("input-send-event", events=[{"type": "btn", "data": {"button": "left", "down": down}}])
            time.sleep(0.3)

    def log(self):
        path = self.work / "server.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def wait_for(self, text, seconds):
        """Waits until the guest has reported `text` to the test web server."""
        end = time.time() + seconds
        while time.time() < end:
            if text in self.log():
                return True
            if self.qemu.poll() is not None:
                return False
            time.sleep(0.2)
        return False

    def read(self, name):
        return (self.work / name).read_text(encoding="utf-8", errors="replace")
