# Fedora and Arch as the base (experiment, 28 December 2026)

Not for merging. Measured in virtual machines on GitHub, never on a laptop. Run 52392707681.
Arch has no boot loader signed by Microsoft, so it uses Fedora's signed boot loader and kernel, with Fedora's drivers and firmware.

| Whole image, bytes | Debian 13 | Fedora 45 | Arch (26 December) |
|---|---|---|---|
| Everything | 816,816,128 | 952,612,864 | 1,066,440,704 |
| Trimmed (zstd, 256 KB blocks) | 567,525,512 | 644,646,912 | 707,438,592 |
| Trimmed, tighter (zstd 22, 1 MB blocks) | 533 million | 605,423,616 | 664,655,872 |

"Trimmed" is one rule for all three: `trim.py` from the Debian experiment, then `match.py`.

| Trimmed, packed alone | Debian | Fedora | Arch |
|---|---|---|---|
| Programs and libraries | 228,151,296 | 263,053,312 | 325,885,952 |
| Drivers | 86,847,488 | 125,648,896 | the same |
| Firmware | 225,927,168 | 225,214,464 | the same |

Seconds from boot loader to exam page, slowest of 12 starts on AMD EPYC 7763 (the slowest processor GitHub gives), limit 5.0:
Debian full 5.05, trimmed 4.91, tighter 5.20. Fedora 4.99, 4.90, 5.16. Arch 5.95, 5.08, 5.37.
On three newer processors (4 starts each) all trimmed images stayed under 5.0.
The Debian image packed with xz took 9.7 to 12.2 s in an earlier run, so xz is not usable.

Lockdown (Secure Boot and BIOS), missing student and all three hardware checks passed for all six Fedora and Arch images.

What had to change:
- Fedora's `nftables.service` reads `/etc/sysconfig/nftables.conf`, so our firewall was not loaded and no service failed. The lockdown test caught it.
- On both, NetworkManager replaced `/etc/resolv.conf`, so allowed host names did not resolve.
- Fedora's kernel makes no loop device until asked (`max_loop=8`).
