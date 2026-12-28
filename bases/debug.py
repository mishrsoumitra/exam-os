#!/usr/bin/python3
"""debug.py ISO WORK KERNEL INITRD: starts the ISO with another RAM disk and shows all messages."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "test"))
from vm import Machine
iso, work, kernel, initrd = sys.argv[1:]
line = ("panic=10 noresume systemd.gpt_auto=0 lsm=landlock,lockdown,yama loglevel=7 console=tty0 console=ttyS0 "
        "systemd.journald.forward_to_console=1 systemd.log_target=journal")
with Machine(iso, work, bios=True, devices=("-kernel", kernel, "-initrd", initrd, "-append", line, "-no-reboot")) as vm:
    vm.wait_for("page loaded", 50)
    vm.wait_for("saved /journal.txt", 40)
    print(vm.log())
