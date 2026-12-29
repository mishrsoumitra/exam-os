#!/usr/bin/env python3
"""Fast tests that need no image. Run: python3 -m unittest discover -v -s test -p unit_test.py"""
import csv
import fnmatch
import errno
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


def load_script(name, folder=KIOSK):
    with mock.patch.object(sys, "dont_write_bytecode", True):
        loader = importlib.machinery.SourceFileLoader(pathlib.Path(name).stem.replace("-", "_"), str(folder / name))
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


hardware = load_script("hardware-check")
trim = load_script("trim.py", ROOT)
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

    def test_hardware_check_is_complete_unless_shortened(self):
        self.assertIn("CHECK_HARDWARE=display,wifi,bluetooth,camera,microphone,speakers\n", self.apply("")["exam.conf"])
        self.assertIn("CHECK_HARDWARE=camera\n", self.apply("CHECK_HARDWARE=camera\n")["exam.conf"])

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


class Hardware(unittest.TestCase):
    """The hardware check against made-up /sys and /proc folders."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        for name, value in (("SYS", self.root / "sys"), ("PROC", self.root / "proc"),
                            ("WIFI_PROFILE", self.root / "wifi"), ("RESULT", self.root / "hardware.txt"),
                            ("CONFIG", self.root / "exam.conf"), ("PATIENCE_SECONDS", 0)):
            patch = mock.patch.object(hardware, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def file(self, path, text=""):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n")

    def device(self, path, driver="", **files):
        for name, text in files.items():
            self.file(f"{path}/{name}", text)
        (self.root / path).mkdir(parents=True, exist_ok=True)
        if driver:
            (self.root / path / "driver").symlink_to(f"/drivers/{driver}")

    def pci(self, slot, kind, driver="", vendor="0x8086"):
        self.device(f"sys/bus/pci/devices/{slot}", driver, **{"class": kind, "vendor": vendor})

    def status(self, item):
        with mock.patch("builtins.print"):
            return hardware.patiently(item, 0)

    def screen(self, driver, status="connected"):
        self.device("sys/class/drm/card1/device", driver)
        self.file("sys/class/drm/card1-eDP-1/status", status)

    def test_display(self):
        self.assertEqual(self.status("display"), "failed")
        self.screen("simple-framebuffer")
        self.assertEqual(self.status("display"), "failed")

    def test_display_with_its_own_driver(self):
        self.screen("i915")
        self.assertEqual(self.status("display"), "ok")

    def test_display_driver_without_a_screen_is_not_enough(self):
        self.screen("nouveau", "disconnected")
        self.assertEqual(self.status("display"), "failed")

    def wifi(self, flags="0x1003", state="up"):
        self.pci("0000:01:00.0", "0x028000", "iwlwifi")
        (self.root / "sys/class/net/wlan0/phy80211").mkdir(parents=True)
        self.file("sys/class/net/wlan0/flags", flags)
        self.file("sys/class/net/wlan0/operstate", state)

    def test_wifi_missing_is_not_the_same_as_failed(self):
        self.assertEqual(self.status("wifi"), "missing")
        self.pci("0000:01:00.0", "0x028000")
        self.assertEqual(self.status("wifi"), "failed")

    def test_wifi_joins_the_exam_network(self):
        self.wifi(state="down")
        self.assertEqual(self.status("wifi"), "ok", "no exam Wi-Fi is set")
        self.file("wifi")
        self.assertEqual(self.status("wifi"), "not joined")
        self.file("proc/net/route", "Iface\tDestination\nenp1s0\t00000000\t0101A8C0")
        self.assertEqual(self.status("wifi"), "ok", "online by cable")

    def test_wifi_switches(self):
        self.wifi(flags="0x1002", state="down")
        self.device("sys/class/rfkill/rfkill0", type="wlan", hard="0", soft="1")
        self.assertEqual(self.status("wifi"), "failed")
        self.assertEqual((self.root / "sys/class/rfkill/rfkill0/soft").read_text(), "0", "a software block is undone")
        self.file("sys/class/rfkill/rfkill0/hard", "1")
        self.assertEqual(self.status("wifi"), "off")
        self.file("sys/class/net/wlan0/flags", "0x1003")
        self.assertEqual(self.status("wifi"), "ok", "a laptop that wrongly reports a switch")

    def usb(self, kind, driver=""):
        self.device("sys/bus/usb/devices/1-1:1.0", driver, bInterfaceClass=kind[:2], bInterfaceSubClass=kind[2:4],
                    bInterfaceProtocol=kind[4:])

    def test_bluetooth_without_an_adapter(self):
        self.assertEqual(self.status("bluetooth"), "missing")
        self.usb("e00101")
        self.assertEqual(self.status("bluetooth"), "failed")

    def adapter(self, up_error=None, address=b"\1\2\3\4\5\6", features=0x40):
        """A pretend adapter behind the kernel's control calls. Returns the calls made."""
        (self.root / "sys/class/bluetooth/hci0").mkdir(parents=True)
        (self.root / "sys/class/bluetooth/hci0:12").mkdir()
        calls = []

        def ioctl(_socket, call, argument):
            calls.append(call)
            if call == hardware.HCIDEVUP and up_error:
                raise OSError(up_error, os.strerror(up_error))
            if call == hardware.HCIGETDEVINFO:
                argument[10:16] = address
                argument[25] = features
        names = {"AF_BLUETOOTH": 31, "BTPROTO_HCI": 1, "SOCK_RAW": 3, "socket": mock.MagicMock()}
        for patch in (mock.patch.multiple(hardware.socket, create=True, **names),
                      mock.patch.object(hardware.fcntl, "ioctl", ioctl)):
            patch.start()
            self.addCleanup(patch.stop)
        return calls

    def test_bluetooth_works_and_is_switched_off_again(self):
        calls = self.adapter()
        self.assertEqual(self.status("bluetooth"), "ok")
        self.assertEqual(calls[-1], hardware.HCIDEVDOWN)

    def test_bluetooth_that_was_on_is_switched_off_too(self):
        calls = self.adapter(up_error=errno.EALREADY)
        self.assertEqual(self.status("bluetooth"), "ok")
        self.assertEqual(calls[-1], hardware.HCIDEVDOWN)

    def test_bluetooth_does_not_answer(self):
        self.adapter(up_error=errno.ETIMEDOUT)
        self.assertEqual(self.status("bluetooth"), "failed")

    def test_bluetooth_too_old_for_the_hall_devices(self):
        self.adapter(features=0)
        self.assertEqual(self.status("bluetooth"), "unsupported")

    def test_camera_without_a_device(self):
        self.assertEqual(self.status("camera"), "missing")
        self.pci("0000:00:05.0", "0x048000", "intel-ipu6")
        self.assertEqual(self.status("camera"), "unsupported")
        self.usb("0e0100", "uvcvideo")
        self.assertEqual(self.status("camera"), "failed")

    def test_camera_takes_a_picture(self):
        (self.root / "sys/class/video4linux/video0").mkdir(parents=True)
        for answer, expected in (((True, b"took a picture", ""), "ok"), ((False, b"", "no picture"), "failed")):
            with mock.patch.object(hardware, "is_camera", return_value=True), \
                    mock.patch.object(hardware, "as_exam_user", return_value=answer):
                self.assertEqual(self.status("camera"), expected)

    def sound(self, name, card=0, number=0):
        for direction in "pc":
            self.device(f"sys/class/sound/pcmC{card}D{number}{direction}")
            self.file(f"proc/asound/card{card}/pcm{number}{direction}/info", f"card: {card}\nid: {name}\nname: x")

    def test_sound_missing_is_not_the_same_as_failed(self):
        # Sound through a screen cable, on the graphics card, is no speaker.
        self.pci("0000:03:00.0", "0x030000", "amdgpu")
        self.pci("0000:03:00.1", "0x040300", "snd_hda_intel")
        self.sound("HDMI 0", number=3)
        self.assertEqual((self.status("speakers"), self.status("microphone")), ("missing", "missing"))
        self.pci("0000:00:1f.3", "0x040100", "sof-audio-pci-intel-tgl")
        self.assertEqual((self.status("speakers"), self.status("microphone")), ("failed", "failed"))

    def test_sound_is_tried_until_a_device_works(self):
        self.sound("ALC257 Analog", card=1)
        self.sound("DMIC (*)", card=1, number=6)
        self.assertEqual(hardware.sound_devices("c"), ["1,0", "1,6"])

        def run(*command):
            return (True, b"\1\2", "") if "plughw:1,6" in command else (False, b"", "Input/output error")
        with mock.patch.object(hardware, "as_exam_user", run):
            self.assertEqual(self.status("microphone"), "ok")
        with mock.patch.object(hardware, "as_exam_user", return_value=(True, b"", "")):
            self.assertEqual(self.status("microphone"), "failed")

    def test_device_in_use_by_an_app_is_fine(self):
        done = mock.Mock(returncode=1, stdout=b"", stderr=b"audio open error: Device or resource busy\n")
        with mock.patch.object(hardware.subprocess, "run", return_value=done):
            self.assertEqual(hardware.as_exam_user("arecord"), (True, b"", "in use"))

    def test_messages(self):
        self.file("exam.conf", "CHECK_HARDWARE=camera, wifi,typo")
        with mock.patch("builtins.print") as printed, mock.patch.object(hardware.time, "clock_gettime", return_value=1.0,
                                                                       create=True):
            hardware.main()
        lines = (self.root / "hardware.txt").read_text().splitlines()
        self.assertEqual([line.partition(":")[0] for line in lines], ["Wi-Fi", "Camera"])
        self.assertIn("typo", str(printed.call_args_list))

    def test_one_broken_check_does_not_hide_the_others(self):
        with mock.patch.dict(hardware.CHECKS, display=mock.Mock(side_effect=KeyError("x"))):
            self.assertEqual(self.status("display"), "failed")

    def test_the_check_can_be_empty_or_is_complete(self):
        self.assertEqual(hardware.wanted_items("CHECK_HARDWARE=\n"), [])
        self.assertEqual(hardware.wanted_items(""), list(hardware.CHECKS))

    def test_nothing_in_the_start_waits_for_the_check(self):
        units = ROOT / "overlay/etc/systemd/system"
        self.assertNotIn("WantedBy", (units / "exam-hardware.service").read_text())
        for unit in filter(pathlib.Path.is_file, units.rglob("*")):
            if not unit.name.startswith("exam-hardware."):
                self.assertNotIn("exam-hardware", unit.read_text(), unit.name)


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


    def test_sound_survives_starting_in_the_wrong_order(self):
        # Like the real one, this wireplumber gives up if pipewire is not ready yet.
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            for name, script in (("exam", "exec sleep 6"),
                                 ("pipewire", f"sleep 1; touch {folder}/ready; exec sleep 60"),
                                 ("wireplumber", f"[ -e {folder}/ready ] || exit 69; echo $$ > {folder}/sound; exec sleep 60"),
                                 ("pipewire-pulse", "exec sleep 60")):
                (folder / name).write_text(f"#!/bin/sh\n{script}\n")
                (folder / name).chmod(0o755)
            subprocess.run([KIOSK / "run-apps", folder / "exam", ""], check=True, stderr=subprocess.DEVNULL,
                           env={"PATH": f"{folder}:{os.environ['PATH']}"})
            self.assertTrue((folder / "sound").exists(), "wireplumber was not started again")
            time.sleep(3)
            sound = int((folder / "sound").read_text())
            self.assertFalse(os.path.exists(f"/proc/{sound}"), "sound outlived the exam")


class Trim(unittest.TestCase):
    """What trim.py removes from the image, on small made-up folders."""

    def firmware(self, folder, files, links=()):
        for name in files:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).touch()
        for name, target in links:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / name).symlink_to(target)

    def test_intel_wifi_keeps_the_newest_file_that_the_driver_knows(self):
        files = {f"intel/iwlwifi/iwlwifi-{name}.ucode" for name in
                 ("so-a0-72", "so-a0-89", "bz-b0-100", "bz-b0-c106", "bz-b0-c107", "bz-b0-c108", "8265-36", "new-c109")}
        drop = trim.old_intel_wifi(files, {"iwlwifi-so-a0-89.ucode", "iwlwifi-bz-a0-c107.ucode", "other.bin"})
        self.assertEqual({name.split("iwlwifi-")[1] for name in files - drop},
                         {"so-a0-89.ucode", "bz-b0-c107.ucode", "8265-36.ucode", "new-c109.ucode"})

    def test_modules_that_kept_ones_need_stay(self):
        paths = {"uvcvideo": "drivers/media/usb/uvc/uvcvideo.ko.xz", "dvb_core": "drivers/media/dvb-core/dvb-core.ko.xz",
                 "mxb": "drivers/media/pci/mxb.ko.xz", "helper": "drivers/crypto/helper.ko.xz",
                 "sd_mod": "drivers/scsi/sd_mod.ko.xz", "sdx": "drivers/scsi/sd_mod_other.ko.xz"}
        self.assertEqual(trim.modules_to_keep(paths, {"uvcvideo": ["helper"], "mxb": ["dvb_core"]}),
                         {"uvcvideo", "helper", "sd_mod"})

    def test_a_file_that_a_kept_link_points_to_is_noticed(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            self.firmware(folder, ["ti/audio/speaker.bin", "ti/other.bin"],
                          [("SPEAKER1.bin", "ti/audio/speaker.bin"), ("gone.bin", "ti/none.bin")])
            self.assertEqual(trim.lost_links(folder, {"ti/audio/speaker.bin", "ti/other.bin"}),
                             {"SPEAKER1.bin": "ti/audio/speaker.bin"})
            self.assertEqual(trim.lost_links(folder, {"ti/other.bin"}), {})

    def test_a_rule_that_matches_nothing_stops_the_build(self):
        self.assertEqual(trim.matching({"a/b/c.bin", "ax.bin"}, ["a"]), {"a/b/c.bin"})
        with self.assertRaises(SystemExit):
            trim.matching({"a/b/c.bin"}, ["a", "z*"])

    def test_laptop_firmware_is_on_no_list(self):
        names = ["ti/audio/tas2781/TAS2XXX387D.bin", "TAS2XXX387D.bin", "cirrus/cs35l41-dsp1-spk-prot.bin", "qca/hpbtfw21.tlv",
                 "ath11k/WCN6855/hw2.0/amss.bin", "ath12k/WCN7850/hw2.0/amss.bin", "ath10k/QCA6174/hw3.0/firmware-6.bin",
                 "mediatek/WIFI_RAM_CODE_MT7922_1.bin", "mediatek/BT_RAM_CODE_MT7961_1_2_hdr.bin", "mediatek/mt7925/x.bin",
                 "nvidia/ga102/gsp/gsp-570.144.bin", "brcm/brcmfmac4350-pcie.bin", "mrvl/pcie8897_uapsta.bin", "intel/sof/x.ri"]
        for pattern in " ".join(trim.DROP_FIRMWARE.values()).split():
            for name in names:
                self.assertFalse(fnmatch.fnmatchcase(name, pattern) or fnmatch.fnmatchcase(name, pattern + "/*"), (name, pattern))


class Shipped(unittest.TestCase):
    """Settings that must not be loosened by accident."""

    def test_example_settings_hold_no_secrets(self):
        text = (ROOT / "exam.example.conf").read_text(encoding="utf-8")
        for line in ("WIFI_SSID=", "WIFI_PASSWORD=", "BLOCK_VM=yes", "SHOW_BOOT_TIME=no", "EXAM_URL=https://example.com/",
                     "ALLOWED_HOSTS=", "PROCTOR_APP="):
            self.assertIn(line, text.splitlines())

    def test_trial_settings_hold_no_secrets(self):
        lines = (ROOT / "test/trial.conf").read_text(encoding="utf-8").splitlines()
        for line in ("WIFI_SSID=", "WIFI_PASSWORD=", "EXAM_URL=https://example.com/", "ALLOWED_HOSTS=", "PROCTOR_APP=",
                     "SHOW_BOOT_TIME=yes"):
            self.assertIn(line, lines)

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
        for name in ("gnome-initial-setup", "cloud-init", "sudo", "openssh-server", "udisks2", "gvfs", "snapd", "xterm", "bluez"):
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
