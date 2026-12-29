#!/usr/bin/env python3
"""debug_start.py ISO WORKDIR SECONDS: starts an image that reports to the serial
port and prints what it said, with a picture of the screen."""
import base64
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "test"))
from vm import Machine  # noqa: E402

iso, work, seconds = sys.argv[1], pathlib.Path(sys.argv[2]), int(sys.argv[3])
with Machine(iso, work) as vm:
    vm.wait_for("saved /journal.txt", seconds)
    vm.screenshot("screen")
    time.sleep(1)
    print(vm.log())
print((work / "serial.log").read_text(errors="replace")[-60000:])
for name in ("checks.txt", "journal.txt"):
    if (work / name).exists():
        print(f"== {name}\n{vm.read(name)[-60000:]}")
print("SCREEN", base64.b64encode((work / "screen.png").read_bytes()).decode())
