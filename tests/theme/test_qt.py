import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import REPO, needs_gtk_theme, needs_jinja

from adapters.qt_common import _painted, fusion_button
from engine import config
from engine.adapter import Adapter
from engine.color import channels
from engine.paths import Paths

FONT = {"family": "JetBrainsMono Nerd Font", "size": 11}
PLUGINS = {5: "/usr/lib/qt/plugins", 6: "/usr/lib/qt6/plugins"}


def formatted(version, font=FONT):
    return Adapter.load(REPO / f"theming/adapters/qt{version}").filters["qt_font"](font)


class Format(unittest.TestCase):
    def test_qt5_uses_ten_fields_and_the_old_weight_scale(self):
        self.assertEqual(formatted(5), '"JetBrainsMono Nerd Font,11,-1,5,50,0,0,0,0,0"')

    def test_qt6_uses_sixteen_fields_and_leaves_stretch_unset(self):
        fields = formatted(6).strip('"').split(",")
        self.assertEqual((len(fields), fields[4], fields[14]), (16, "400", "0"))

    def test_family_and_size_are_configurable(self):
        for version in (5, 6):
            self.assertTrue(formatted(version, {"family": "X", "size": 7}).startswith('"X,7,'))


class Fusion(unittest.TestCase):
    def test_buttons_end_up_with_the_colour_that_was_asked_for(self):
        for wanted in ("#373b40", "#45475a", "#e6e9ef", "#ffffff", "#000000"):
            painted = "#" + "".join(f"{round(part * 255):02x}" for part in _painted(fusion_button(wanted)))
            for got, expected in zip(channels(painted), channels(wanted)):
                self.assertAlmostEqual(got, expected, delta=6, msg=f"{wanted} is painted {painted}")


@needs_jinja
@needs_gtk_theme  # a whole theme is applied
class RealQt(unittest.TestCase):
    """Render through the real qt5ct and qt6ct plugins, offscreen, in a temporary home."""

    def probe(self, version, home):
        plugin = Path(PLUGINS[version]) / f"platformthemes/libqt{version}ct.so"
        if not (plugin.exists() and shutil.which("g++") and shutil.which("pkg-config")):
            self.skipTest("needs g++, pkg-config and the qt5ct/qt6ct plugins")
        flags = subprocess.run(["pkg-config", "--cflags", "--libs", f"Qt{version}Widgets"],
                               capture_output=True, text=True)
        if flags.returncode:
            self.skipTest(f"needs the Qt{version} development files")
        program = f"{home}/probe"
        subprocess.run(["g++", "-std=c++17", "-fPIC", str(Path(__file__).with_name("qt_probe.cpp")),
                        "-o", program, *flags.stdout.split()], check=True)
        env = {"HOME": str(home), "PATH": os.environ["PATH"], "LANG": "C.UTF-8",
               "QT_QPA_PLATFORM": "offscreen", "QT_QPA_PLATFORMTHEME": f"qt{version}ct"}
        result = subprocess.run([program, FONT["family"], str(FONT["size"])], env=env,
                                capture_output=True, text=True, timeout=30, check=True)
        font, colors, style = result.stdout.strip().split("\n")
        family, *numbers = font.split("|")
        return (family, *map(int, numbers)), colors.split(), style

    def check(self, version):
        """Apply a theme with the real command, then ask Qt what it sees."""
        with tempfile.TemporaryDirectory() as home:
            for args in (("apply", "nord"), ("set", "font.ui_size", str(FONT["size"]))):
                subprocess.run([sys.executable, str(REPO / "theming/sys-theme"), "--home", home, *args],
                               check=True, capture_output=True, timeout=30)
            (family, size, stretch, width, expected), colors, style = self.probe(version, home)
            paths = Paths.detect(home)
            role = config.resolve(config.load_preset(paths, "nord"), config.load_settings(paths))["role"]
            role["button"] = fusion_button(role["chrome"])
        self.assertEqual((family, size, stretch), (FONT["family"], FONT["size"], 0))
        self.assertAlmostEqual(width, expected, delta=expected * 0.15)
        self.assertEqual(colors, [role[name] for name in (
            "background", "foreground", "view", "foreground", "button", "foreground",
            "accent", "on_accent", "link", "raised", "foreground", "foreground_dim")])
        self.assertEqual(style, "QFusionStyle")

    def test_qt5(self):
        self.check(5)

    def test_qt6(self):
        self.check(6)


if __name__ == "__main__":
    unittest.main()
