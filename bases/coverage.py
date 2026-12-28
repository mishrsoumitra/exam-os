#!/usr/bin/python3
"""coverage.py OLD_ROOT NEW_ROOT: hardware that one image knows and the other does not.
Compares the device IDs that the drivers list, and the firmware files that they name."""
import collections, pathlib, re, subprocess, sys

def system(root):
    kernel = next((pathlib.Path(root) / "usr/lib/modules").iterdir())
    ids, names = {}, {}
    for line in (kernel / "modules.alias").read_text().splitlines():
        if line.startswith("alias "):
            _, alias, module = line.split()
            ids[alias] = module
    for item in (kernel / "modules.builtin.modinfo").read_bytes().split(b"\0"):
        module, _, rest = item.decode(errors="replace").partition(".")
        key, _, value = rest.partition("=")
        if key == "alias": ids[value] = module + " (built in)"
        if key == "firmware": names.setdefault(value, module)
    files = [str(p) for p in (kernel / "kernel").rglob("*.ko*")]
    for start in range(0, len(files), 200):
        for path in files[start:start + 200]: pass
        out = subprocess.run(["modinfo", "-0", *files[start:start + 200]], capture_output=True).stdout.decode(errors="replace")
        module = ""
        for field in out.split("\0"):
            key, _, value = field.partition(":")
            if key.strip() == "filename": module = pathlib.Path(value.strip()).name.split(".ko")[0]
            if key.strip() == "firmware": names.setdefault(value.strip(), module)
    fw = pathlib.Path(root) / "usr/lib/firmware"
    present = {n for n in names if any(fw.glob(n) if "*" in n else [1] if (fw / n).exists() else [])}
    return kernel.name, len(files), ids, names, present

a, b = system(sys.argv[1]), system(sys.argv[2])
print("KERNELS", a[0], a[1], "modules;", b[0], b[1], "modules")
for title, x, y in (("ONLY IN FIRST", a, b), ("ONLY IN SECOND", b, a)):
    known = {re.sub(r"\W|built in", "", m).replace("-", "_") for m in y[2].values()}
    for bus in ("pci", "usb", "sdio", "acpi", "hid", "hdaudio", "i2c", "sdw", "platform", "dmi"):
        gone = collections.Counter(m for i, m in x[2].items() if i.startswith(bus + ":") and i not in y[2])
        total = sum(1 for i in x[2] if i.startswith(bus + ":"))
        print(f"{title} {bus}: {sum(gone.values())} of {total} IDs:", ", ".join(f"{m}{'' if m in y[2].values() or m + ' (built in)' in y[2].values() else '[no driver]'}={n}" for m, n in gone.most_common(70)))
    gone = collections.defaultdict(list)
    for n in x[4] - y[4]: gone[x[3][n]].append(n)
    print(f"{title} firmware: {len(x[4] - y[4])} of {len(x[4])} named files present:", "; ".join(f"{m}: {' '.join(sorted(f)[:6])}{' +%d' % (len(f) - 6) if len(f) > 6 else ''}" for m, f in sorted(gone.items())))
