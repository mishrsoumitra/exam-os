#!/usr/bin/python3
"""alpine/lean.py ROOT DEBIAN_ROOT: removes programs that Alpine's packages bring
along and nothing in the exam image uses. Drivers and firmware are not touched.

Video and sound formats: only the browser plugins that the Debian image also has
stay, so the browser can do the same in both.
"""
import pathlib
import re
import shutil
import subprocess
import sys

root, debian = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
PROGRAMS = """bash busybox bbsuid coreutils kmod python3 python3.\\d+ cage bwrap xdg-dbus-proxy setpriv dbus-daemon seatd nft
dnsmasq NetworkManager wpa_supplicant udevd udevadm ip ss pipewire.* wireplumber wpctl pw-.* spa-.* aplay arecord amixer alsactl find xargs
glib-compile-schemas fc-cache fc-match ldconfig depmod""".split()
# Loaded by name while running, so no program lists them.
BY_NAME = r"lib(EGL|GLESv2|GLX|GL|gbm|wayland-egl|wayland-cursor|gtk-4|webkitgtk-6\.0|javascriptcoregtk-6\.0|girepository-.*|nss_.*|vulkan|Xcursor)\.so.*"
JUNK = """usr/lib/python3*/ensurepip usr/lib/python3*/idlelib usr/lib/python3*/test usr/lib/python3*/tkinter usr/lib/python3*/turtledemo
usr/lib/python3*/pydoc_data usr/lib/python3*/lib2to3 usr/share/iso-codes usr/share/xml/iso-codes usr/share/directfb* usr/share/hwdata/pci.ids
usr/share/gtk-4.0/emoji usr/lib/gtk-3.0 usr/share/gir-1.0 usr/share/man usr/share/doc usr/share/bash-completion usr/include usr/lib/apk lib/apk var/cache/apk
usr/share/apk usr/lib/libflite* usr/lib/cmake usr/lib/pkgconfig usr/libexec/webkitgtk-6.0/MiniBrowser usr/lib/udev/hwdb.d""".split()


def is_program(path):
    with path.open("rb") as handle:
        return handle.read(4) == b"\x7fELF"


def needs(path):
    listing = subprocess.run(["objdump", "-p", path], capture_output=True, text=True).stdout
    return set(re.findall(r"NEEDED\s+(\S+)", listing))


def size():
    return int(subprocess.check_output(["du", "-sb", "--apparent-size", root]).split()[0]) / 1e6


before = size()
for pattern in JUNK:
    for path in root.glob(pattern):
        shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()
for path in list(root.glob("usr/lib/python3*/**/*.opt-*.pyc")):
    path.unlink()

theirs = {path.name for path in debian.glob("usr/lib/x86_64-linux-gnu/gstreamer-1.0/*.so")}
print("browser plugins in the Debian image:", *sorted(theirs))
for path in root.glob("usr/lib/gstreamer-1.0/*.so"):
    if path.name not in theirs:
        path.unlink()

wanted = re.compile("|".join(PROGRAMS))
for folder in ("bin", "sbin", "usr/bin", "usr/sbin"):
    if (root / folder).is_symlink():
        continue
    for path in (root / folder).iterdir():
        if path.is_file() and not path.is_symlink() and is_program(path) and not wanted.fullmatch(path.name):
            path.unlink()

# Then every library that no remaining program or plugin needs, directly or not.
folders = [root / "lib", root / "usr/lib"]
libraries = {path.name: path for folder in folders if not folder.is_symlink()
             for path in folder.iterdir() if ".so" in path.name and (path.is_file() or path.is_symlink())}
real = {path.resolve() for path in libraries.values()}
todo = [path for path in root.rglob("*") if path.is_file() and not path.is_symlink() and path not in real
        and "firmware" not in path.parts and "modules" not in path.parts and is_program(path)]
todo += [path for name, path in libraries.items() if re.fullmatch(BY_NAME, name) or name.startswith(("ld-musl", "libc.musl"))]
seen, kept = set(), set()
while todo:
    path = todo.pop()
    if path in seen:
        continue
    seen.add(path)
    for name in needs(path):
        if name in libraries:
            kept.add(name)
            todo.append(libraries[name])
        elif not list(root.glob(f"usr/lib/*/{name}")):
            print(f"not found: {name}, wanted by {path.relative_to(root)}")
files = {libraries[name].resolve() for name in kept} | {path.resolve() for path in seen}
gone = []
for name, path in libraries.items():
    if path.resolve() not in files:
        gone.append(name)
for name in gone:
    libraries[name].unlink()
for path in root.rglob("*"):
    if path.is_symlink() and path.parent.name in ("bin", "sbin", "lib") and not path.exists() and not str(path.readlink()).startswith("/"):
        path.unlink()
print("libraries removed:", *sorted(gone))
print(f"lean: {before:.1f} MB before, {size():.1f} MB after, unpacked")
