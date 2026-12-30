import shutil
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

import support  # noqa: F401  (sets up the import path)

from engine import config, wallpaper
from engine.color import contrast
from engine.errors import ConfigError

# Hand-written in the shape Matugen 4.2 uses; not captured output.
MATERIAL = {
    "surface_container_lowest": "#0d0e13", "surface": "#121318", "surface_container_low": "#1a1b21",
    "surface_container_high": "#292a2f", "surface_container_highest": "#33343a",
    "surface_bright": "#38393f", "on_surface": "#e3e1e9", "on_surface_variant": "#c5c6d0",
    "outline": "#8f909a", "primary": "#b4c5ff", "secondary": "#c1c5dd", "tertiary": "#e2bbdb",
    "primary_fixed": "#dbe1ff", "tertiary_fixed_dim": "#e2bbdb", "error": "#ffb4ab",
}


def document(**changes):
    colors = {**MATERIAL, **changes}
    return {"colors": {name: {"dark": {"color": value}} for name, value in colors.items()},
            "base16": {"base00": {"dark": {"color": "#2d408a"}}}}


class Material(unittest.TestCase):
    def generate(self, result):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "private name.png"
            image.write_bytes(b"image")
            return wallpaper.generate(image, "wall", extract=lambda *_: result)

    def test_palette_comes_from_material_colours_not_base16(self):
        palette = self.generate(document())["palette"]
        self.assertEqual(tuple(palette), config.PALETTE_KEYS)
        self.assertEqual((palette["base"], palette["mauve"], palette["red"]),
                         ("#1a1b21", "#b4c5ff", "#ffb4ab"))
        self.assertNotIn("#2d408a", palette.values())

    def test_roles_stay_separate_from_the_palette(self):
        data = self.generate(document())
        self.assertNotIn("roles", data)  # only added where contrast needs it
        self.assertIn("error", self.generate(document(error="#803030"))["roles"])
        preset = config.Preset.parse("wall", data, "test")
        settings = config.read_toml(support.REPO / "theming/settings.toml")
        self.assertEqual(config.resolve(preset, settings)["role"]["accent"], "#b4c5ff")

    def test_success_and_warning_keep_their_hue_and_contrast(self):
        palette = self.generate(document())["palette"]
        red, green, blue = (int(palette["green"][i:i + 2], 16) for i in (1, 3, 5))
        self.assertGreater(green, max(red, blue))
        for key in ("green", "yellow", "red", "text"):
            self.assertGreater(contrast(palette[key], palette["base"]), 4.5)

    def test_result_is_repeatable_loadable_and_hides_the_file_name(self):
        first, second = self.generate(document()), self.generate(document())
        self.assertEqual(first, second)
        text = config.dump_toml(first)
        self.assertNotIn("private", text)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wall.toml"
            path.write_text(text)
            self.assertEqual(config.read_toml(path), first)

    def test_rejects_unexpected_output(self):
        incomplete = document()
        del incomplete["colors"]["surface_bright"]
        for result in ({}, {"colors": {"primary": "#ffffff"}}, incomplete, document(primary="red")):
            with self.subTest(str(result)[:40]), self.assertRaises(ConfigError):
                self.generate(result)


@unittest.skipUnless(shutil.which("matugen"), "needs matugen, which is optional")
class RealMatugen(unittest.TestCase):
    def test_images_give_repeatable_readable_themes(self):
        settings = config.read_toml(support.REPO / "theming/settings.toml")
        for top, bottom in (((200, 90, 30), (20, 30, 60)), ((40, 160, 80), (240, 240, 200)),
                            ((90, 90, 95), (200, 200, 205))):
            with self.subTest(top), tempfile.TemporaryDirectory() as tmp:
                image = Path(tmp) / "a.png"
                image.write_bytes(png(top, bottom))
                for variant in config.VARIANTS:
                    data = wallpaper.generate(image, "wall", variant=variant)
                    self.assertEqual(data, wallpaper.generate(image, "wall", variant=variant))
                    preset = config.Preset.parse("wall", data, "test")
                    self.assertEqual(config.contrast_warnings(config.resolve(preset, settings)), [])
                    lighter = contrast(data["palette"]["base"], "#000000") > 10
                    self.assertEqual(lighter, variant == "light")


def png(top, bottom, size=64):
    """A small two-colour image, without needing an imaging library."""
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\0" + bytes(top if y < size // 2 else bottom) * size for y in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


if __name__ == "__main__":
    unittest.main()
