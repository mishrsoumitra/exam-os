#!/usr/bin/python3
"""match.py ROOT DEBIAN_ROOT NAMED: leaves the firmware that the trimmed Debian image also has, plus what a
driver of this kernel names. NAMED is the list that trim.py wrote. So both images are trimmed by one rule."""
import fnmatch, os, pathlib, re, subprocess, sys
root, debian = (pathlib.Path(p) / "usr/lib/firmware" for p in sys.argv[1:3])
named = pathlib.Path(sys.argv[3]).read_text().split()
exact, patterns = {n for n in named if "*" not in n}, [re.compile(fnmatch.translate(n)) for n in named if "*" in n]
theirs = {str(p.relative_to(debian)) for p in debian.rglob("*")}
def size(): return int(subprocess.check_output(["du", "-sb", "--apparent-size", root]).split()[0]) / 1e6
before = size(); keep = set(); gone = {}
paths = [p for p in root.rglob("*") if p.is_symlink() or p.is_file()]
for p in paths:
    rel = str(p.relative_to(root))
    if rel in theirs or rel in exact or any(m.match(rel) for m in patterns):
        while True:  # a link needs what it points at
            keep.add(p)
            if not p.is_symlink(): break
            q = pathlib.Path(os.path.normpath(p.parent / os.readlink(p)))
            if not q.exists() or q in keep: break
            p = q
for p in paths:
    if p not in keep and not any(parent in keep for parent in p.parents):
        rel = str(p.relative_to(root)); top = "/".join(rel.split("/")[:1])
        gone[top] = gone.get(top, 0) + p.lstat().st_size; p.unlink()
print("dropped %7.1f MB raw: firmware that Debian's trimmed image lacks and no driver names:" % (before - size()),
      ", ".join(f"{k} {v/1e6:.1f}" for k, v in sorted(gone.items(), key=lambda i: -i[1])[:25]))
