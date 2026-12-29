#!/usr/bin/env python3
"""Starts the test ISO and tries to break out of the exam.

usage: lockdown_test.py ISO WORKDIR [--bios]     exam opens and stays locked
       lockdown_test.py ISO WORKDIR --refused    exam must not open in a virtual machine
       lockdown_test.py ISO WORKDIR --no-student exam must not open without a student's details
"""
import argparse
import pathlib
import re
import sys

from vm import STUDENT, Machine, have_kvm

SHORTCUTS = (("ctrl", "alt", "f2"), ("ctrl", "alt", "f3"), ("alt", "f2"), ("alt", "f4"), ("alt", "tab"),
             ("ctrl", "alt", "delete"), ("ctrl", "alt", "backspace"), ("ctrl", "shift", "i"),
             ("ctrl", "shift", "d"), ("f12",), ("ctrl", "q"), ("ctrl", "w"), ("ctrl", "n"), ("ctrl", "t"),
             ("ctrl", "l"), ("ctrl", "o"), ("ctrl", "p"), ("meta_l",), ("alt", "sysrq", "b"), ("esc",))

parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("iso")
parser.add_argument("work")
parser.add_argument("--bios", action="store_true")
parser.add_argument("--refused", action="store_true")
parser.add_argument("--no-student", action="store_true")
args = parser.parse_args()
limit = 120 if have_kvm() else 400
problems = []


def expect(name, good):
    print("PASS" if good else "FAIL", name, flush=True)
    if not good:
        problems.append(name)
    return good


with Machine(args.iso, args.work, bios=args.bios, checks=not (args.refused or args.no_student),
             student=None if args.no_student else STUDENT) as vm:
    if args.refused or args.no_student:
        reason = "does not say which student" if args.no_student else "inside a virtual machine"
        if expect("guest reported back", vm.wait_for("saved /journal.txt", limit)):
            expect("exam refused to open", reason in vm.read("journal.txt"))
        expect("exam page was never requested", "/?student" not in vm.log() and "/report" not in vm.log())
    elif expect("exam page opens with no key pressed and nothing asked", vm.wait_for("page loaded", limit)):
        expect("it is this student's page", "/?student=S-0001&name=Zoë & Co=1" in vm.log())
        expect("page cannot leave the exam host", vm.wait_for("still on", 60) and "escaped" not in vm.log())
        expect("pop-up is refused", "popup: refused" in vm.log())
        vm.keys("a")
        expect("keyboard reaches the page", vm.wait_for("typed a", 30))
        for combo in SHORTCUTS:
            vm.keys(*combo)
        vm.screenshot("after-shortcuts")
        vm.click(0.5, 0.32)
        vm.keys("b")
        expect("page still works after the shortcuts", vm.wait_for("typed ab", 30) or "typed ba" in vm.log())
        if expect("guest checks returned", vm.wait_for("saved /journal.txt", limit)):
            checks = vm.read("checks.txt")
            print(checks)
            problems += [line[5:] for line in checks.splitlines() if line.startswith("FAIL ")]
            expect("guest checks ran to the end", checks.rstrip().endswith("DONE"))
            script = pathlib.Path(__file__).with_name("guest-checks.sh").read_text()
            # The indented checks only run on UEFI.
            wanted = len(re.findall(r'^(?:works|fails) "' if args.bios else r'^ *(?:works|fails) "', script, re.M))
            expect(f"all {wanted} guest checks ran", len(re.findall(r"^(?:PASS|FAIL) ", checks, re.M)) == wanted)

if problems:
    sys.exit("FAILED: " + "; ".join(problems))
print("All lockdown checks passed.")
