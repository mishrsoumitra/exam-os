# Experiment: Alpine programs on Debian's signed kernel

Not part of the product. It answers one question: how much smaller does the exam image get when every Debian program is replaced by Alpine Linux's, while Debian's Microsoft-signed boot loader, signed kernel, driver modules and firmware stay the same?

- `build.sh DEBIAN_BUILD NEW_BUILD` takes the unpacked Debian system (`rootfs` and `bootfiles` from the main build) and makes the Alpine one. `../build.sh iso` then packs it as usual.
- `overlay/` replaces systemd: busybox `init` with a short `inittab`, `start-system`, and `service`.
- `test/` has the two guest scripts that asked systemd questions. Everything else is the main test suite, unchanged.
