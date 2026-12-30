#!/usr/bin/env python3
"""Waybar popups: one instance, closed as a whole, nothing left. Calendar dates.

wofi, systemctl and loginctl are stand-ins, so no window opens and no power action runs.
"""
import calendar
import importlib.machinery
import importlib.util
import os
import random
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "waybar/scripts"

# Logs its prompt, then waits for a file with the answer. STUBBORN ignores SIGTERM.
WOFI = """#!/bin/bash
[ -z "$STUBBORN" ] || trap '' TERM
echo "$$ ${*: -1}" >> "$STUB/wofi.log"
while [ ! -e "$STUB/answer" ]; do sleep 0.02; done
cat "$STUB/answer"; rm "$STUB/answer"
"""
ACTION = '#!/bin/bash\necho "${0##*/} $*" >> "$STUB/actions.log"\n'


class PowerMenu(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        for name, text in (("wofi", WOFI), ("systemctl", ACTION), ("loginctl", ACTION)):
            (self.bin / name).write_text(text)
            (self.bin / name).chmod(0o755)
        self.env = {**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}",
                    "XDG_RUNTIME_DIR": str(self.dir), "STUB": str(self.dir)}
        self.addCleanup(self.kill_all)

    def click(self):
        return subprocess.Popen([SCRIPTS / "power-menu.sh"], env=self.env)

    def processes(self):
        """The processes of this test, found by its directory in their environment."""
        found = {}
        for entry in Path("/proc").glob("[0-9]*"):
            try:
                if f"STUB={self.dir}".encode() in (entry / "environ").read_bytes().split(b"\0"):
                    if (entry / "stat").read_text().rsplit(")", 1)[1].split()[0] != "Z":
                        found[int(entry.name)] = (entry / "cmdline").read_bytes().decode()
            except OSError:
                pass
        return found

    def kill_all(self):
        for pid in self.processes():
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def log(self, name):
        path = self.dir / name
        return path.read_text().splitlines() if path.exists() else []

    def wait(self, condition, message):
        end = time.monotonic() + 5
        while not condition():
            self.assertLess(time.monotonic(), end, message)
            time.sleep(0.01)

    def wait_windows(self, count):
        self.wait(lambda: len(self.log("wofi.log")) >= count, f"window {count} did not open")

    def answer(self, text):
        (self.dir / "partial").write_text(text + "\n")
        (self.dir / "partial").rename(self.dir / "answer")

    def open(self):
        before = len(self.log("wofi.log"))
        self.assertEqual(self.click().wait(5), 0)
        self.wait_windows(before + 1)

    def open_submenu(self, option="Shutdown"):
        self.open()
        before = len(self.log("wofi.log"))
        self.answer(option)
        self.wait_windows(before + 1)
        self.assertIn(f"Confirm {option}?", self.log("wofi.log")[-1])

    def assert_closed(self):
        self.wait(lambda: not self.processes(), f"left over: {self.processes()}")

    def test_second_click_closes_the_main_menu(self):
        self.open()
        self.assertEqual(self.click().wait(5), 0)
        self.assertEqual(self.processes(), {})
        self.assertEqual(len(self.log("wofi.log")), 1)

    def test_click_closes_everything_from_every_submenu(self):
        for option in ("Shutdown", "Reboot", "Sleep", "Logout"):
            with self.subTest(option):
                self.open_submenu(option)
                windows = len(self.log("wofi.log"))
                self.assertEqual(self.click().wait(5), 0)
                self.assertEqual(self.processes(), {})
                time.sleep(0.1)
                self.assertEqual(len(self.log("wofi.log")), windows)  # nothing opened again
        self.assertEqual(self.log("actions.log"), [])

    def test_actions_are_the_same(self):
        user = subprocess.check_output(["whoami"], text=True).strip()
        for option, action in (("Shutdown", "systemctl poweroff"), ("Reboot", "systemctl reboot"),
                               ("Sleep", "systemctl suspend"), ("Logout", f"loginctl terminate-user {user}")):
            with self.subTest(option):
                self.open_submenu(option)
                self.answer("Yes")
                self.assert_closed()
                self.assertEqual(self.log("actions.log")[-1], action)

    def test_no_and_cancel_do_nothing(self):
        for text in ("No", ""):
            self.open_submenu()
            self.answer(text)
            self.assert_closed()
        self.assertEqual(self.log("actions.log"), [])

    def test_clicks_one_after_another_alternate(self):
        for number in range(20):
            self.assertEqual(self.click().wait(5), 0)
            windows = [p for p in self.processes().values() if "--session" in p]
            self.assertEqual(bool(windows), number % 2 == 0, f"click {number + 1}")
        self.assertEqual(self.processes(), {})

    def test_clicks_at_the_same_time(self):
        for clicks in (2, 7, 12, 15):
            with self.subTest(clicks):
                running = [self.click() for _ in range(clicks)]
                self.assertEqual([p.wait(20) for p in running], [0] * clicks)
                if clicks % 2:
                    self.wait(lambda: len(self.menus()) == 1, "menu did not open")
                    self.assertEqual(self.click().wait(5), 0)
                self.assertEqual(self.processes(), {})

    def menus(self):
        return [pid for pid, command in self.processes().items() if "/wofi\0" in command]

    def test_never_two_menus_with_random_clicks(self):
        chance = random.Random(1)
        running = []
        for _ in range(40):
            running.append(self.click())
            time.sleep(chance.random() * 0.03)
            self.assertLessEqual(len(self.menus()), 1)
        for process in running:
            process.wait(20)
        self.assert_closed()  # an even number of clicks

    def test_works_after_a_process_dies(self):
        for victim in ("wofi", "session"):
            with self.subTest(victim):
                self.open_submenu()
                wofi = int(self.log("wofi.log")[-1].split()[0])
                leader = os.getpgid(wofi)
                self.assertNotEqual(wofi, leader)
                os.kill(wofi if victim == "wofi" else leader, signal.SIGKILL)
                if victim == "session":  # its window is still open: a click closes it
                    self.wait(lambda: leader not in self.processes(), "still alive")
                    self.assertIn(wofi, self.processes())
                    self.assertEqual(self.click().wait(5), 0)
                self.assert_closed()
                self.open()
                self.assertEqual(self.click().wait(5), 0)
                self.assertEqual(self.processes(), {})
        self.assertEqual(self.log("actions.log"), [])

    def test_state_file_with_the_number_of_another_process(self):
        other = subprocess.Popen(["sleep", "30"], start_new_session=True)
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        (self.dir / "waybar-power-menu.sh.lock").write_text(f"{other.pid}\n")
        self.open()
        self.assertEqual(self.click().wait(5), 0)
        self.assertEqual(self.processes(), {})
        self.assertIsNone(other.poll())

    def test_window_that_ignores_sigterm(self):
        self.env["STUBBORN"] = "1"
        self.open_submenu()
        self.assertEqual(self.click().wait(5), 0)
        self.assertEqual(self.processes(), {})


class CalendarDates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.dont_write_bytecode = True
        loader = importlib.machinery.SourceFileLoader("calendar_popup", str(SCRIPTS / "calendar-popup"))
        cls.popup = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        try:
            loader.exec_module(cls.popup)
        except (ImportError, ValueError) as error:
            raise unittest.SkipTest(f"GTK 3 or GtkLayerShell missing: {error}")

    def test_year_changes(self):
        shift = self.popup.shift_month
        self.assertEqual(shift(date(2026, 12, 1), 1), date(2027, 1, 1))
        self.assertEqual(shift(date(2027, 1, 1), -1), date(2026, 12, 1))
        self.assertEqual(shift(date(2026, 6, 1), -30), date(2023, 12, 1))

    def test_limits(self):
        for start, step in ((date(3, 1, 1), -1), (date(9998, 11, 1), 1)):
            month = start
            for _ in range(24):
                month = self.popup.shift_month(month, step)
                self.popup.month_days(month)

    def test_weekdays_and_lengths(self):
        for year in (1900, 2000, 2024, *range(2025, 2032)):
            for number in range(1, 13):
                month = date(year, number, 1)
                days = self.popup.month_days(month)
                self.assertEqual(len(days), 42)
                for column, day in enumerate(days[:7]):
                    self.assertEqual(day.weekday(), (self.popup.FIRST_WEEKDAY + column) % 7)
                inside = [d.day for d in days if (d.year, d.month) == (year, number)]
                self.assertEqual(inside, list(range(1, calendar.monthrange(year, number)[1] + 1)))
                self.assertIn(month, days[:7])


if __name__ == "__main__":
    unittest.main()
