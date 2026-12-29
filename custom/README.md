# Experiment: programs built from source, drivers from Debian

Not for merging. Buildroot 2026.11.x (d315b345) builds only the programs the exam
needs. Debian's signed boot loader, kernel, drivers and firmware are used unchanged.

Measured on 29 December 2026, GitHub Actions run 52460701136, in virtual machines only.

| Image | Bytes, Debian | Bytes, custom | Difference |
| --- | --- | --- | --- |
| Today's drivers and firmware | 816,814,080 | 679,733,248 | 137,080,832 (17%) |
| Smaller driver set (`size/trim.py laptop`) | 567,748,608 | 475,588,608 | 92,160,000 (16%) |
| Smaller set, less urgent drivers in a second image | not run here | 445,540,352 | |

With the older browser engine 2.52.4 instead of 2.54.6: 674,191,360 (today's drivers).

Start time in seconds (median, lowest to highest; the limit is 5.0 for every start).
Seven machines, four starts of each image on each.

| Processor | Starts | Debian | Debian, smaller | Custom | Custom, smaller |
| --- | --- | --- | --- | --- | --- |
| EPYC 9V45 | 4 | 3.84 (3.74-3.89) | 3.88 (3.80-3.92) | 3.83 (3.76-3.91) | 3.71 (3.67-3.72) |
| Xeon 6975P-C | 12 | 4.11 (4.05-4.64) | 4.05 (3.91-4.14) | 3.96 (3.91-4.53) | 3.92 (3.74-4.87) |
| Xeon 8370C | 4 | 4.51 (4.45-4.68) | 4.36 (4.34-4.48) | 4.15 (4.04-4.21) | 4.15 (4.10-**5.06**) |
| EPYC 7763 | 8 | 5.02 (4.92-**5.14**) | 4.89 (4.69-4.94) | 4.62 (4.46-4.86) | 4.58 (4.46-**6.54**) |

The custom system is usually quicker, but now and then one start takes 0.5 to 2 s
longer. The cause is not known. Two of 28 starts of the smaller custom image broke the
limit, none of the smaller Debian image did.

Secure Boot, lockdown, BIOS start, refusal, missing student and hardware tests pass on
all three custom images. The hardware tests use pretend devices. No real laptop was tried.

## What is lost
- No media framework (GStreamer): the built-in browser is built without video and audio.
- No Xwayland: programs that need X11 do not open.
- No LLVM: without a working 3D driver, drawing uses Mesa's basic software renderer.
- No Debian packages: every library an exam app needs must be added and built.
- Drivers and firmware are the same files as in the Debian image of the same set.

## Upkeep
- Buildroot had WebKitGTK 2.52.4 on 29 December 2026, Debian 13 security 2.54.5, the
  newest was 2.54.6. For 2.54.6 we had to change Buildroot's recipe ourselves.
- A full build takes hours: 147 minutes for the base, then the browser engine.
- `exam_defconfig` lacks two things that `repairs.yml` adds afterwards: Mesa's softpipe
  driver and nftables sets in dnsmasq. A build from the start should include them.
