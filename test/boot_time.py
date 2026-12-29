#!/usr/bin/env python3
"""Critical test: it boots fast.

usage: boot_time.py ISO WORKDIR [--starts N] [--limit SECONDS]

Measures from the moment the PC's firmware starts our boot loader until the
exam page is drawn on screen. Every start must be within the limit. The
firmware's own time is shown but not counted, because we cannot change it.

It needs hardware virtualization (/dev/kvm). Without it the test fails instead
of being skipped, because a time from an emulated processor means nothing.
"""
import argparse
import os
import pathlib
import re
import sys

from vm import Machine, have_kvm

LIMIT = 5.0

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("iso")
parser.add_argument("work", type=pathlib.Path)
parser.add_argument("--starts", type=int, default=3)
parser.add_argument("--limit", type=float, default=LIMIT)
parser.add_argument("--allow-emulation", action="store_true",
                    help="run without /dev/kvm to try out this script; the result is still a failure")
args = parser.parse_args()

if not have_kvm() and not args.allow_emulation:
    sys.exit("FAILED: no access to /dev/kvm, so the boot time cannot be measured here")

rows = []
for number in range(1, args.starts + 1):
    with Machine(args.iso, args.work / f"start-{number}", checks=False, cpus=min(4, os.cpu_count())) as vm:
        if not vm.wait_for("saved /journal.txt", 120 if have_kvm() else 400):
            sys.exit(f"FAILED: start {number} never showed the exam page")
        journal = vm.read("journal.txt")
        if "exam-kiosk.service: Scheduled restart" in journal:
            sys.exit(f"FAILED: in start {number} the exam stopped and had to restart")
        shown = re.search(r"exam page shown ([\d.]+) s", journal)
        if not shown or vm.firmware_done is None:
            sys.exit(f"FAILED: start {number} did not report its times")
        system = float(shown[1])
        # When Linux started, on this computer's clock: when the guest's uptime
        # arrived here, minus that uptime.
        linux_started = float(vm.read("uptime.txt.received")) - float(vm.read("uptime.txt"))
        loader = linux_started - vm.firmware_done
        rows.append((vm.firmware_done - vm.start, loader, system, loader + system))
        print(f"start {number}: {vm.read('analyze.txt').splitlines()[0]}", flush=True)

lines = [f"| Start | PC firmware (not counted) | Boot loader | Linux to exam page | **Counted** (limit {args.limit:g} s) |",
         "|---|---|---|---|---|"]
lines += [f"| {n} | {row[0]:.2f} s | {row[1]:.2f} s | {row[2]:.2f} s | **{row[3]:.2f} s** |"
          for n, row in enumerate(rows, 1)]
# GitHub hands out faster and slower processors, so a time means little without this.
processor = re.search(r"model name\s*: (.*)", pathlib.Path("/proc/cpuinfo").read_text(encoding="utf-8"))
report = "\n".join(lines) + f"\n\nProcessor: {processor[1] if processor else 'unknown'}"
print(report)
if "GITHUB_STEP_SUMMARY" in os.environ:
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as handle:
        handle.write(f"### Boot time (virtual machine)\n\n{report}\n\nA real laptop and stick will differ.\n")

if "GITHUB_ACTIONS" in os.environ:
    # The journal has the wrong times for kernel messages from before it started.
    for name in ("dmesg.txt", "journal.txt"):
        print(f"::group::{name} of the first start")
        print((args.work / "start-1" / name).read_text(encoding="utf-8", errors="replace"))
        print("::endgroup::")

slowest = max(row[3] for row in rows)
if not have_kvm():
    sys.exit("FAILED: measured on an emulated processor, which says nothing about a PC")
if slowest > args.limit:
    sys.exit(f"FAILED: the slowest start took {slowest:.2f} s, over the {args.limit:g} s limit")
print(f"Passed: the slowest start took {slowest:.2f} s, within {args.limit:g} s")
