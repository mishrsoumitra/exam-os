#!/usr/bin/env python3
"""Starts the image for timing real laptops once, and checks that it shows its page.

usage: trial_test.py ISO WORKDIR

The page is a public one, so the test computer needs the internet.
"""
import sys

from vm import Machine, have_kvm

with Machine(sys.argv[1], sys.argv[2], checks=False, student=None) as vm:
    if not vm.wait_for("saved /journal.txt", 120 if have_kvm() else 400):
        sys.exit("FAILED: the image did not report back")
    vm.screenshot("page")
    if "exam page shown" not in vm.read("journal.txt"):
        sys.exit("FAILED: the example page was not shown")
print("Passed: the example page was shown. See page.png for the start-up time below it.")
