#!/usr/bin/env python3
"""Tests the hardware check with the kernel's pretend devices.

usage: hardware_test.py ISO WORKDIR healthy    everything works, nothing is shown
       hardware_test.py ISO WORKDIR problems   most devices missing, Bluetooth broken
       hardware_test.py ISO WORKDIR app        the same with an app instead of the browser

Pretend devices prove the check itself. They do not prove that a real laptop's
camera, Wi-Fi, Bluetooth or sound works: only a real laptop can.
"""
import argparse
import pathlib
import re
import sys

from vm import Machine, have_kvm

SOUND = ("-audiodev", "none,id=sound", "-device", "intel-hda", "-device", "hda-duplex,audiodev=sound")
ITEMS = ("display", "wifi", "bluetooth", "camera", "microphone", "speakers")
EXPECTED = {
    "healthy": dict.fromkeys(ITEMS, "ok"),
    "problems": {"display": "ok", "wifi": "missing", "bluetooth": "failed", "camera": "missing",
                 "microphone": "missing", "speakers": "missing"},
    "app": {"display": "ok", "wifi": "missing", "bluetooth": "failed", "camera": "missing",
            "microphone": "ok", "speakers": "ok"},
}

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("iso")
parser.add_argument("work")
parser.add_argument("scenario", choices=EXPECTED)
args = parser.parse_args()
limit = 150 if have_kvm() else 600
problems = []


def expect(name, good):
    print("PASS" if good else "FAIL", name, flush=True)
    if not good:
        problems.append(name)
    return good


def close_message(vm):
    """Clicks down the left side, where the button is, until the page is back."""
    before = vm.log().count("page height")
    for step in range(8, 90, 3):
        vm.click(0.06, step / 100)
        if vm.log().count("page height") > before:
            return True
    return False


prepare = (pathlib.Path(__file__).with_name("pretend_devices.py").read_text(encoding="utf-8")
           .replace("@SCENARIO@", args.scenario))
with Machine(args.iso, args.work, checks="hardware-checks.sh", prepare=prepare,
             devices=() if args.scenario == "problems" else SOUND) as vm:
    if expect("exam page opens", vm.wait_for("page loaded", limit)) and \
            expect("hardware check finished", vm.wait_for("saved /journal.txt", limit)):
        checks, journal = vm.read("checks.txt"), vm.read("journal.txt")
        print(checks)
        found = dict(re.findall(r"^hardware (\w+): ([a-z ]+) \(", checks, re.M))
        for item, wanted in EXPECTED[args.scenario].items():
            expect(f"{item} is {wanted}, was {found.get(item)}", found.get(item) == wanted)
        shown = re.search(r"exam page shown ([\d.]+) s", journal)
        started = re.search(r"hardware check started ([\d.]+) s", journal)
        if expect("page and check report their times", shown and started):
            print(f"page shown at {shown[1]} s, check started at {started[1]} s")
            expect("the check starts soon after the page or app",
                   float(started[1]) - float(shown[1]) < (10 if have_kvm() else 25))
            # With an app, the check starts a fixed time after the app does.
            if args.scenario != "app":
                expect("the check starts only after the exam page is shown", float(started[1]) >= float(shown[1]))
        expect("the check ran to its end", "STATE active" in checks and checks.rstrip().endswith("DONE"))
        expect("Python can use Bluetooth", re.search(r"^PYTHON 31 1$", checks, re.M))
        expect("the exam account cannot switch Bluetooth on", "EXAM USER SWITCHED" not in checks)
        expect("Bluetooth is left off", "BLUETOOTH off" in checks)
        expect("nothing in the image can pair", "PAIRING SOFTWARE" not in checks)
        vm.screenshot("result")
        if args.scenario == "healthy":
            expect("no message is shown", "hardware message shown" not in journal)
        if args.scenario == "problems":
            expect("a message is shown", "hardware message shown" in journal)
            vm.keys("a")
            expect("the student can keep typing", vm.wait_for("typed a", 30))
            expect("the message can be closed", close_message(vm))
            vm.keys("b")
            expect("typing goes on after closing it", vm.wait_for("typed ab", 30))
            expect("the exam page never lost the keyboard", "lost the keyboard" not in vm.log())
            vm.screenshot("closed")
        if args.scenario == "app":
            recorded = re.search(r"standin recorded (\d+) bytes", journal)
            expect("an app can record sound", recorded and int(recorded[1]) > 10000)
            played = expect("an app can play sound", "standin played" in journal)
            if not (recorded and played):
                print("\n".join(line for line in journal.splitlines()
                                if re.search(r"start-session|pipewire|wireplumber|hardware-check|snd_", line)))

if problems:
    sys.exit("FAILED: " + "; ".join(problems))
print("All hardware checks passed.")
