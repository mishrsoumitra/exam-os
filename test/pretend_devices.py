"""Runs as root inside the test virtual machine, before the exam opens. It uses
the pretend devices that the kernel has for tests. The shipped image has the
drivers for these, but never loads them. vm.py passes this file on, with
SCENARIO filled in."""
import os
import pathlib
import struct
import subprocess
import time

SCENARIO = "@SCENARIO@"


def load(*command):
    subprocess.run(["modprobe", *command], check=True)


def ready():
    if os.path.exists("/run/log/exam.log"):  # the Alpine experiment has no systemd
        open("/run/exam-test-ready", "w", encoding="utf-8").close()
        return
    subprocess.run(["systemd-notify", "--ready"], check=True)


# What the pretend Bluetooth adapter answers, by command. Anything else gets zeros.
ANSWERS = {
    0x1001: struct.pack("<BHBHH", 9, 0, 9, 0, 0),           # version 5.0
    0x1003: bytes([0, 0, 0, 0, 0x60, 0, 0, 0]),             # Low Energy only
    0x1005: struct.pack("<HBHH", 251, 0, 8, 0),             # buffers
    0x1009: bytes([1, 2, 3, 4, 5, 0]),                      # address
    0x2002: struct.pack("<HB", 251, 8),                     # Low Energy buffers
}


def bluetooth(answers):
    load("hci_vhci")
    port = os.open("/dev/vhci", os.O_RDWR)
    os.write(port, b"\xff\x00")
    ready()
    while True:
        packet = os.read(port, 1024)
        if packet[0] == 1 and answers:
            command = struct.unpack_from("<H", packet, 1)[0]
            body = struct.pack("<BHB", 1, command, 0) + ANSWERS.get(command, bytes(64)).ljust(64, b"\0")
            os.write(port, bytes([4, 0x0E, len(body)]) + body)


if SCENARIO == "healthy":
    load("vivid", "n_devs=1", "node_types=0x1")
    load("mac80211_hwsim", "radios=1")
elif SCENARIO == "app":
    # A stand-in for an app from the apps folder: reports on sound, then opens a page.
    app = pathlib.Path("/usr/lib/exam-kiosk/apps/standin")
    app.write_text("""#!/bin/bash
(
  sleep 12
  wpctl status
  timeout 3 pw-record /tmp/recorded.wav
  echo "standin recorded $(stat -c %s /tmp/recorded.wav) bytes"
  pw-play /tmp/recorded.wav && echo "standin played"
) >&2 &
exec /usr/lib/exam-kiosk/kiosk
""", encoding="utf-8")
    app.chmod(0o755)
    settings = pathlib.Path("/run/exam/env")
    settings.write_text(settings.read_text().replace("EXAM_APP=browser", "EXAM_APP=standin"))

if SCENARIO == "healthy":
    # Switched off by software, as some laptops start. The check must undo it.
    time.sleep(0.5)
    for switch in pathlib.Path("/sys/class/rfkill").glob("rfkill*"):
        (switch / "soft").write_text("1")
bluetooth(answers=SCENARIO == "healthy")
