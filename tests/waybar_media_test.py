#!/usr/bin/env python3
"""Media module of Waybar, with stand-in players on a private D-Bus session."""
import json
import os
import queue
import subprocess
import sys
import threading
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "waybar/scripts/media-status"

# Reads "status|artist|title" lines and becomes that player.
PLAYER = r"""
import sys, threading
from gi.repository import Gio, GLib
XML = '''<node><interface name="org.mpris.MediaPlayer2.Player">
<property name="PlaybackStatus" type="s" access="read"/>
<property name="Metadata" type="a{sv}" access="read"/></interface></node>'''
IFACE = "org.mpris.MediaPlayer2.Player"
state = {"PlaybackStatus": GLib.Variant("s", "Stopped"), "Metadata": GLib.Variant("a{sv}", {})}
bus = Gio.bus_get_sync(Gio.BusType.SESSION)
bus.register_object("/org/mpris/MediaPlayer2", Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0],
                    None, lambda *a: state[a[4]], None)
Gio.bus_own_name_on_connection(bus, "org.mpris.MediaPlayer2." + sys.argv[1], 0, None, None)
loop = GLib.MainLoop()
def apply(line):
    status, artist, title = line.rstrip("\n").split("|")
    data = {}
    if title: data["xesam:title"] = GLib.Variant("s", title)
    if artist: data["xesam:artist"] = GLib.Variant("as", [artist])
    state.update(PlaybackStatus=GLib.Variant("s", status), Metadata=GLib.Variant("a{sv}", data))
    bus.emit_signal(None, "/org/mpris/MediaPlayer2", "org.freedesktop.DBus.Properties",
                    "PropertiesChanged", GLib.Variant("(sa{sv}as)", (IFACE, state, [])))
def read():
    for line in sys.stdin: GLib.idle_add(apply, line)
    GLib.idle_add(loop.quit)
threading.Thread(target=read, daemon=True).start()
loop.run()
"""


class Media(unittest.TestCase):
    def setUp(self):
        self.lines = queue.Queue()
        self.module = self.start([SCRIPT], stdout=subprocess.PIPE)
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()
        self.expect("")

    def start(self, command, **options):
        process = subprocess.Popen(command, text=True, **options)
        self.addCleanup(self.stop, process)
        return process

    def stop(self, process):
        process.kill()
        process.wait()
        if process is self.module:
            self.reader.join()
        for stream in (process.stdin, process.stdout):
            if stream:
                stream.close()

    def read(self):
        for line in self.module.stdout:
            self.lines.put(json.loads(line))

    def player(self, name):
        return self.start([sys.executable, "-c", PLAYER, name], stdin=subprocess.PIPE)

    def set(self, player, line):
        player.stdin.write(line + "\n")
        player.stdin.flush()

    def expect(self, text):
        """Wait for this text; the lines before it may be intermediate states."""
        seen = []
        while True:
            try:
                line = self.lines.get(timeout=5)
            except queue.Empty:
                self.fail(f"expected {text!r}, got {seen}")
            seen.append(line["text"])
            if line["text"] == text:
                return line

    def test_a_closed_tab_leaves_no_text(self):
        brave = self.player("brave.instance1")
        self.set(brave, "Playing|Channel|Video")
        line = self.expect("▶ Channel - Video")
        self.assertEqual(line["tooltip"], "brave\nChannel — Video")
        self.assertEqual(line["class"], "playing")
        self.set(brave, "Stopped||")  # The browser stays open
        self.expect("")
        self.set(brave, "Playing|Channel|Other")
        self.expect("▶ Channel - Other")

    def test_stopped_with_its_title_is_hidden_and_paused_is_not(self):
        player = self.player("vlc")
        self.set(player, "Playing|A|B")
        self.expect("▶ A - B")
        self.set(player, "Paused|A|B")
        self.assertEqual(self.expect("▶ A - B")["class"], "paused")
        self.set(player, "Stopped|A|B")
        self.expect("")

    def test_the_player_that_plays_wins_and_a_closed_one_is_forgotten(self):
        spotify, brave = self.player("spotify"), self.player("brave.instance1")
        self.set(spotify, "Paused|Band|Song")
        self.expect("\U000f04c7 Band - Song")
        self.set(brave, "Playing||Video")
        self.expect("▶ Video")
        brave.stdin.close()
        self.expect("\U000f04c7 Band - Song")
        spotify.stdin.close()
        self.expect("")

    def test_long_titles(self):
        player = self.player("vlc")
        self.set(player, f"Playing|Artist|{'t' * 30}")
        self.expect("▶ " + "t" * 30)
        self.set(player, f"Playing|Artist|{'t' * 31}")
        self.expect("▶ Artist")


if __name__ == "__main__":
    if "WAYBAR_MEDIA_TEST" not in os.environ:
        os.environ["WAYBAR_MEDIA_TEST"] = "1"
        os.execvp("dbus-run-session", ["dbus-run-session", "--", sys.executable, *sys.argv])
    unittest.main()
