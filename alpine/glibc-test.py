#!/usr/bin/env python3
"""alpine/glibc-test.py ISO WORKDIR: does the unmodified Electron program open the page?"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "test"))
from vm import Machine  # noqa: E402

with Machine(sys.argv[1], sys.argv[2], checks=False) as vm:
    good = vm.wait_for("page loaded", 120)
    vm.wait_for("still on", 20)
    vm.keys("a")
    typed = vm.wait_for("typed a", 15)
    vm.wait_for("saved /journal.txt", 60)
    print(vm.log())
print("GLIBC program opened the page:", good, "- keyboard reaches it:", typed)
sys.exit(not good)
