#!/usr/bin/env python3
"""Fast tests that need no image. Run: python3 -m unittest discover -v -s test -p unit_test.py"""
import csv
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
KIOSK = ROOT / "overlay/usr/lib/exam-kiosk"
BOOT_LIMIT = 5.0


def load_script(name):
    with mock.patch.object(sys, "dont_write_bytecode", True):
        loader = importlib.machinery.SourceFileLoader(name.replace("-", "_"), str(KIOSK / name))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
    return module


def load_kiosk():
    """Imports the browser without GTK, which build machines do not have."""
    gi = types.ModuleType("gi")
    gi.require_version = lambda *_: None
    repository = types.ModuleType("gi.repository")
    for name in ("Gdk", "Gio", "GLib", "Gtk", "WebKit"):
        setattr(repository, name, mock.MagicMock())
    repository.Gtk.Application = object
    with mock.patch.dict(sys.modules, {"gi": gi, "gi.repository": repository}):
        return load_script("kiosk")


kiosk = load_kiosk()
student_details = load_script("student-details")


class PageRules(unittest.TestCase):
    rules = kiosk.Rules("https://exam.example.org/start", "login.example.com, *.cdn.example.net")

    def test_allowed(self):
        for uri in ("https://exam.example.org/q/2", "https://login.example.com/", "https://a.cdn.example.net/x",
                    "https://EXAM.example.org/", "about:blank"):
            self.assertTrue(self.rules.allows(uri), uri)

    def test_blocked(self):
        for uri in ("https://example.org/", "https://exam.example.org.evil.com/", "https://evilcdn.example.net/",
                    "https://exam.example.org@evil.com/", "http://exam.example.org/", "file:///etc/passwd",
                    "data:text/html,x", "javascript:alert(1)", "ftp://exam.example.org/", "https://[broken/", ""):
            self.assertFalse(self.rules.allows(uri), uri)

    def test_bad_exam_address(self):
        for url in ("", "exam.example.org", "file:///x", "https://"):
            with self.assertRaises(ValueError):
                kiosk.Rules(url, "")


class Zoom(unittest.TestCase):
    @staticmethod
    def monitor(width, millimetres):
        screen = mock.Mock()
        screen.get_width_mm.return_value = millimetres
        screen.get_scale.return_value = 1
        screen.get_geometry.return_value = mock.Mock(width=width)
        return screen

    def test_auto(self):
        self.assertEqual(kiosk.pick_zoom("auto", self.monitor(1920, 527)), 1.0)
        self.assertEqual(kiosk.pick_zoom("auto", self.monitor(3840, 309)), 2.75)
        self.assertEqual(kiosk.pick_zoom("auto", self.monitor(1920, 0)), 1.0)
        self.assertEqual(kiosk.pick_zoom("auto", None), 1.0)

    def test_fixed_is_kept_in_range(self):
        self.assertEqual(kiosk.pick_zoom("1.5", None), 1.5)
        self.assertEqual(kiosk.pick_zoom("99", None), 4.0)


class Network(unittest.TestCase):
    header = "Iface\tDestination\tGateway\n"

    def ready(self, routes, resolver):
        with tempfile.TemporaryDirectory() as folder:
            pathlib.Path(folder, "route").write_text(self.header + routes)
            pathlib.Path(folder, "resolv.conf").write_text(resolver)
            return kiosk.network_ready(f"{folder}/route", f"{folder}/resolv.conf")

    def test_needs_a_route_and_a_name_server(self):
        way_out, local = "enp0s2\t00000000\t0202000A\n", "enp0s2\t0002000A\t00000000\n"
        server = "# comment\nnameserver 10.0.2.3\n"
        self.assertTrue(self.ready(local + way_out, server))
        self.assertFalse(self.ready(local, server))
        self.assertFalse(self.ready(way_out, "# nameserver goes here\n"))
        self.assertFalse(kiosk.network_ready("/nonexistent", "/nonexistent"))


class BootTimes(unittest.TestCase):
    def times(self, launch, handover):
        with tempfile.TemporaryDirectory() as folder:
            pathlib.Path(folder, "bootloader_launch_ns").write_text(launch)
            pathlib.Path(folder, "exitbootservice_end_ns").write_text(handover)
            return kiosk.boot_times(3.0, folder)

    def test_split(self):
        firmware, loader, system = self.times("6000000000\n", "7500000000\n")
        self.assertAlmostEqual((firmware, loader, system), (6.0, 1.5, 3.0))

    def test_missing_or_nonsense(self):
        self.assertEqual(kiosk.boot_times(3.0, "/nonexistent"), (None, None, 3.0))
        self.assertEqual(self.times("0", "0"), (None, None, 3.0))
        self.assertEqual(self.times("8", "7"), (None, None, 3.0))

    def test_recorded_laptops_are_within_the_limit(self):
        with open(ROOT / "test/real-laptops.csv", newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        if not rows:
            print("\n::warning::No real laptop has been timed yet, see test/real-laptops.csv")
        for row in rows:
            with self.subTest(laptop=row["laptop"], stick=row["usb_stick"]):
                self.assertLessEqual(float(row["boot_loader_s"]) + float(row["exam_os_s"]), BOOT_LIMIT)


class Settings(unittest.TestCase):
    def apply(self, text):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            (folder / "exam.conf").write_text(text, encoding="utf-8")
            (folder / "nft").write_text(f'#!/bin/sh\necho "$@" >> {folder}/nft.log\n')
            (folder / "nft").chmod(0o755)
            done = subprocess.run(["bash", KIOSK / "apply-config", folder / "exam.conf"], check=True,
                                  stderr=subprocess.PIPE, text=True,
                                  env={"PATH": f"{folder}:{os.environ['PATH']}", "EXAM_ROOT": str(folder)})
            files = {path.name: path.read_text(encoding="utf-8") for path in (folder / "run").rglob("*") if path.is_file()}
            files["modes"] = {path.name: path.stat().st_mode & 0o777 for path in (folder / "run").rglob("*")}
            files["nft"] = (folder / "nft.log").read_text() if (folder / "nft.log").exists() else ""
            files["errors"] = done.stderr
            return files

    def test_only_listed_hosts_reach_the_name_server(self):
        files = self.apply("EXAM_URL=https://user@exam.example.org:8443/a?b=c:d\n"
                           "ALLOWED_HOSTS=*.cdn.example.net, login.example.com ,two words,bad/host,10.1.2.3\r\n")
        servers = re.findall(r"^server=/(.*)/127\.0\.0\.53$", files["dnsmasq.conf"], re.M)
        self.assertEqual(servers, ["debian.pool.ntp.org", "exam.example.org", "cdn.example.net", "login.example.com"])
        self.assertIn("no-resolv", files["dnsmasq.conf"])
        self.assertNotIn("nftset=/debian.pool.ntp.org/", files["dnsmasq.conf"])
        self.assertIn("allowed4 { 10.1.2.3 }", files["nft"])
        self.assertIn("webports { 8443 }", files["nft"])
        self.assertIn("two words", files["errors"])
        self.assertIn("bad/host", files["errors"])

    def test_settings_are_never_executed(self):
        files = self.apply("EXAM_URL=https://$(touch /tmp/exam-os-pwned).example.org/\nPATH=/evil\nEXAM_APP=../../bin/sh\n"
                           "PROCTOR_APP=a b\nKEYBOARD_LAYOUT=us;reboot\n")
        self.assertFalse(os.path.exists("/tmp/exam-os-pwned"))
        self.assertEqual(files["env"], "XKB_DEFAULT_LAYOUT=us\nEXAM_APP=invalid\nPROCTOR_APP=invalid\nBLOCK_VM=yes\n")

    def test_virtual_machines_are_refused_unless_switched_off(self):
        for value, expected in (("no", "no"), ("yes", "yes"), ("", "yes"), ("NO", "yes")):
            self.assertIn(f"BLOCK_VM={expected}\n", self.apply(f"BLOCK_VM={value}\n")["env"])

    def test_wifi(self):
        files = self.apply("EXAM_URL=https://e.org/\nWIFI_SSID=Hall é1\nWIFI_PASSWORD=pa ss\\#;=1\n")
        profile = files["exam-wifi.nmconnection"]
        self.assertIn("ssid=" + ";".join(str(byte) for byte in "Hall é1".encode()) + ";\n", profile)
        self.assertIn("psk=pa ss\\\\#;=1\n", profile)
        self.assertEqual(files["modes"]["exam-wifi.nmconnection"], 0o600)
        self.assertNotIn("pa ss", files["exam.conf"] + files["env"])

    def test_no_wifi_profile_without_a_name(self):
        self.assertNotIn("exam-wifi.nmconnection", self.apply("EXAM_URL=https://e.org/\n"))


class Student(unittest.TestCase):
    """The block is read from a stick that a student may have changed."""

    @staticmethod
    def block(data, length=None, checksum=None, version="EXAM-STUDENT 1"):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        length = len(data) if length is None else length
        checksum = checksum or hashlib.sha256(data).hexdigest()
        return f"{version}\n{length}\n{checksum}\n".encode() + data + bytes(200)

    def test_valid(self):
        for details in ({"student_id": "S-0001"}, {"student_id": "S-1", "name": "Zoë O'Neil", "hall": ""},
                        {"student_id": "S-2", "name": "क्\u200dष = \"x\""}):
            self.assertEqual(student_details.parse(self.block(details)), details)

    def test_sample_from_the_burning_app(self):
        # The same file is in the burning app's repository, as docs/sample-block.bin.
        details = student_details.parse((ROOT / "test/sample-block.bin").read_bytes())
        self.assertEqual(details["student_id"], "S-0001")

    def test_no_student(self):
        for empty in (b"", bytes(65536)):
            self.assertEqual(student_details.parse(empty), {})

    def test_damaged_or_changed(self):
        good = {"student_id": "S-0001"}
        many = {"student_id": "x"} | {f"k{n}": "v" for n in range(50)}
        for name, block in {
            "garbage": b"\x7fELF" + bytes(range(256)),
            "only a header": b"EXAM-STUDENT 1",
            "other version": self.block(good, version="EXAM-STUDENT 2"),
            "wrong checksum": self.block(good, checksum="0" * 64),
            "wrong length": self.block(good, length=5),
            "huge length": self.block(good, length=99999),
            "negative length": self.block(good, length=-1),
            "not text": self.block(b"\xff\xfe"),
            "not JSON": self.block(b"{"),
            "nested": self.block(b"[" * 50000),
            "a list": self.block(["student_id"]),
            "a number": self.block({"student_id": 7}),
            "no student": self.block({"name": "x"}),
            "empty student": self.block({"student_id": ""}),
            "bad key": self.block(good | {"EXAM_URL": "x"}),
            "line break": self.block(good | {"name": "a\nSTUDENT_MISSING="}),
            "half character": self.block(b'{"student_id": "\\ud800"}'),
            "long value": self.block(good | {"name": "x" * 1001}),
            "too many": self.block(many),
            "twice": self.block(b'{"student_id": "a", "student_id": "b"}'),
        }.items():
            with self.subTest(name), self.assertRaises(ValueError):
                student_details.parse(block)

    def run_main(self, address, block):
        with tempfile.TemporaryDirectory() as folder:
            conf = pathlib.Path(folder, "exam.conf")
            conf.write_text(f"EXAM_URL={address}\n")
            with mock.patch.object(sys, "stdin", mock.Mock(buffer=io.BytesIO(block))), \
                    mock.patch.object(sys, "stderr", io.StringIO()):
                student_details.main(conf, folder)
            return json.loads(pathlib.Path(folder, "student.json").read_text()), pathlib.Path(folder, "student.env").read_text()

    def test_exam_needs_the_details_it_names(self):
        address = "https://e.org/start?student={student_id}&hall={hall}"
        block = self.block({"student_id": "S-1", "hall": "B"})
        self.assertEqual(self.run_main(address, block)[1], "STUDENT_MISSING=\n")
        self.assertEqual(self.run_main(address, self.block({"student_id": "S-1"}))[1], "STUDENT_MISSING=hall\n")
        self.assertEqual(self.run_main(address, b"damaged"), ({}, "STUDENT_MISSING=student_id\n"))
        self.assertEqual(self.run_main("https://e.org/", bytes(65536)), ({}, "STUDENT_MISSING=\n"))

    def test_details_cannot_change_where_the_exam_opens(self):
        nasty = "x&admin=1#/../?a=b@evil.example/%0a é"
        address = kiosk.fill_in("https://e.org/start/{student_id}?n={name}", {"student_id": nasty, "name": nasty})
        self.assertTrue(address.startswith("https://e.org/start/x%26admin%3D1%23%2F..%2F%3Fa%3Db%40evil.example%2F%250a%20%C3%A9?n=x%26"))
        self.assertTrue(kiosk.Rules("https://e.org/", "").allows(address))
        for bad in ("https://{student_id}/", "https://a@{name}.org/x", "e.org/{name}", ""):
            with self.assertRaises(ValueError):
                kiosk.fill_in(bad, {"student_id": "a", "name": "b"})

    def test_other_settings_never_see_the_details(self):
        self.assertNotIn("student", (KIOSK / "apply-config").read_text(encoding="utf-8").lower())


class RunApps(unittest.TestCase):
    def test_proctor_is_restarted_and_ends_with_the_exam(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            (folder / "exam").write_text("#!/bin/sh\nexec sleep 7\n")
            (folder / "proctor").write_text(f"#!/bin/sh\necho $$ >> {folder}/started\nexec sleep 1\n")
            for name in ("exam", "proctor"):
                (folder / name).chmod(0o755)
            subprocess.run([KIOSK / "run-apps", folder / "exam", folder / "proctor"], check=True, stderr=subprocess.DEVNULL)
            time.sleep(3)
            started = (folder / "started").read_text().split()
            self.assertGreaterEqual(len(started), 2)
            time.sleep(3)
            self.assertEqual((folder / "started").read_text().split(), started, "proctor outlived the exam")


class Shipped(unittest.TestCase):
    """Settings that must not be loosened by accident."""

    def test_example_settings_hold_no_secrets(self):
        text = (ROOT / "exam.example.conf").read_text(encoding="utf-8")
        for line in ("WIFI_SSID=", "WIFI_PASSWORD=", "BLOCK_VM=yes", "SHOW_BOOT_TIME=no", "EXAM_URL=https://example.com/",
                     "ALLOWED_HOSTS=", "PROCTOR_APP="):
            self.assertIn(line, text.splitlines())

    def test_real_settings_and_apps_are_not_in_git(self):
        done = subprocess.run(["git", "-C", ROOT, "ls-files", "exam.conf", "apps"], check=True,
                              stdout=subprocess.PIPE, text=True)
        self.assertEqual(done.stdout.split(), ["apps/README"])

    def test_boot_menu_is_locked(self):
        text = (ROOT / "grub.cfg").read_text(encoding="utf-8")
        self.assertRegex(text, r'(?m)^set superusers="locked"$')
        self.assertNotIn("password", text.replace("has no password", "").replace("without a password", ""))
        for option in ("panic=10", "systemd.gpt_auto=0"):
            self.assertIn(option, text)
        self.assertNotIn("systemd.debug", text)

    def test_early_start_has_no_shell_to_drop_into(self):
        text = (ROOT / "early/init").read_text(encoding="utf-8")
        code = [line for line in text.splitlines()[1:] if not line.startswith("#")]
        self.assertNotRegex("\n".join(code), r"\b(sh|ash|setsid|getty|login)\b")
        self.assertTrue(code[-1].startswith("exec switch_root /new /usr/lib/exam-kiosk/first"))

    def test_console_switching_stays_off(self):
        script = (KIOSK / "start-session").read_text(encoding="utf-8")
        self.assertRegex(script, r"\nunprivileged=\(setpriv .*--no-new-privs\)\n")
        command = script.split('\nexec "${unprivileged[@]}" ')[1]
        self.assertNotRegex(command, r"cage\b.* -\w*s\b.* --")

    def test_no_extra_ways_in(self):
        packages = (ROOT / "packages.txt").read_text(encoding="utf-8").split()
        for name in ("gnome-initial-setup", "cloud-init", "sudo", "openssh-server", "udisks2", "gvfs", "snapd", "xterm"):
            self.assertNotIn(name, packages)


class NoConflictMarkers(unittest.TestCase):
    """systemd only warns about lines it does not know, so a half-finished merge
    in a unit file would still start and pass the other tests."""

    def test_no_file_has_conflict_markers(self):
        found = []
        for path in ROOT.rglob("*"):
            if ".git" in path.parts or path.is_symlink() or not path.is_file():
                continue
            if path.suffix in (".iso", ".bin", ".pyc"):
                continue
            for number, line in enumerate(path.read_bytes().splitlines(), 1):
                if line.startswith((b"<" * 7 + b" ", b">" * 7 + b" ")):
                    found.append(f"{path.relative_to(ROOT)}:{number}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
