#!/usr/bin/env python3
"""Fast tests that need no image. Run: python3 -m unittest discover -v -s test -p unit_test.py"""
import csv
import importlib.machinery
import importlib.util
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


def load_kiosk():
    """Imports the browser without GTK, which build machines do not have."""
    gi = types.ModuleType("gi")
    gi.require_version = lambda *_: None
    repository = types.ModuleType("gi.repository")
    for name in ("Gdk", "Gio", "GLib", "Gtk", "WebKit"):
        setattr(repository, name, mock.MagicMock())
    repository.Gtk.Application = object
    with mock.patch.dict(sys.modules, {"gi": gi, "gi.repository": repository}), \
            mock.patch.object(sys, "dont_write_bytecode", True):
        loader = importlib.machinery.SourceFileLoader("kiosk", str(KIOSK / "kiosk"))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader("kiosk", loader))
        loader.exec_module(module)
    return module


kiosk = load_kiosk()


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
        self.assertEqual(servers, ["ntp.ubuntu.com", "exam.example.org", "cdn.example.net", "login.example.com"])
        self.assertIn("no-resolv", files["dnsmasq.conf"])
        self.assertNotIn("nftset=/ntp.ubuntu.com/", files["dnsmasq.conf"])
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
        for name in ("sudo", "openssh-server", "udisks2", "gvfs", "snapd", "xterm"):
            self.assertNotIn(name, packages)


if __name__ == "__main__":
    unittest.main()
