# Why not Fedora or Arch

We built the exam image on both in December 2026 to see if either is smaller than Debian 13. Neither is, so the image stays on Debian.

Measured in virtual machines on GitHub, never on a laptop. The scripts are not part of this repository's build. They are in [the experiment's last commit](https://github.com/mishrsoumitra/exam-os/tree/c7dbb81a65d5b23c4c58eb08a3435d4aa9f4030a/bases), and the final numbers come from [this run](https://github.com/mishrsoumitra/exam-os/actions/runs/52392707681).

Arch has no boot loader signed by Microsoft, so it uses Fedora's signed boot loader and kernel, with Fedora's drivers and firmware.

| Whole image, bytes | Debian 13 | Fedora 45 | Arch (26 December) |
|---|---|---|---|
| Everything | 816,816,128 | 952,612,864 | 1,066,440,704 |
| Trimmed (zstd, 256 KB blocks) | 567,525,512 | 644,646,912 | 707,438,592 |
| Trimmed, tighter (zstd 22, 1 MB blocks) | about 533 million | 605,423,616 | 664,655,872 |

"Trimmed" uses the same rules for all three. They are the experiment's rules, an earlier form of the `trim.py` in this repository.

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

Fedora 45 is supported until 8 December 2027. Its boot loader has both of Microsoft's signatures, 2011 and 2023.

What had to change, if anyone tries again:
- Fedora's `nftables.service` reads `/etc/sysconfig/nftables.conf`, so our firewall was not loaded and no service failed. The lockdown test caught it.
- On both, NetworkManager replaced `/etc/resolv.conf`, so allowed host names did not resolve.
- Fedora's kernel makes no loop device until asked (`max_loop=8`).
