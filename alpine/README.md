# Experiment: Alpine programs on Debian's signed kernel

Not part of the product. It answers one question: how much smaller does the exam image get when every Debian program is replaced by Alpine Linux's, while Debian's Microsoft-signed boot loader, signed kernel, driver modules and firmware stay the same?

- `build.sh DEBIAN_BUILD NEW_BUILD` takes the unpacked Debian system (`rootfs` and `bootfiles` from the main build) and makes the Alpine one. `../build.sh iso` then packs it as usual.
- `overlay/` replaces systemd: busybox `init` with a short `inittab`, `start-system`, and `service`.
- `test/` has the two guest scripts that asked systemd questions. Everything else is the main test suite, unchanged.
- `glibc-app.sh` adds Debian's libraries in a folder of their own and an unmodified Electron program, which Alpine cannot run by itself.

## Result (2026-12-28, virtual machines only)

Every version passed the lockdown tests (Secure Boot and old-style BIOS) and the hardware check. Sizes are the whole image in bytes, packed the same way (zstd 19, 256 KB blocks). Times are boot loader start to exam page, 18 starts each on six GitHub machines (EPYC 9V45, EPYC 9V74, Xeon 6975P-C).

| Drivers and firmware | Debian | Alpine | Debian mean (slowest) | Alpine mean (slowest) |
|---|---|---|---|---|
| All, as today | 816,816,128 | 765,550,592 | 4.09 s (4.92) | 3.54 s (3.79) |
| Without what no laptop needs (`trim.py`) | 567,750,656 | 548,577,280 | 4.00 s (4.09) | 3.50 s (3.77) |
| The same, with libraries for one glibc desktop program (sum of measured parts) | 575,950,848 | 648,982,528 | not measured | not measured |

- With tighter packing (zstd 22, 1 MB blocks) the trimmed Alpine image is 517,898,240 bytes, mean 3.65 s.
- Alpine's packages without `lean.py` give 802,332,672 bytes: the browser and the graphics libraries are as big as Debian's.
- Not tested: real laptops, Wi-Fi, 3D graphics, the power button, the clock. The slowest GitHub processor (EPYC 7763) did not come up.
- Lost against the Debian image: programs that need X11 (no Xwayland), and language data other than English in the browser's formatting functions.
- Alpine keeps no dated archive of old packages like Debian's, so an identical rebuild needs our own copy.
