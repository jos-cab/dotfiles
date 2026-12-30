import colorsys
import unittest

from support import REPO, Sandbox

from engine import config
from engine.color import channels, contrast, difference, lightness, readable, step
from engine.errors import ConfigError
from engine.paths import Paths

NORD = (REPO / "theming/presets/nord.toml").read_text().split("\n# Slightly")[0]  # no [roles]


class Presets(Sandbox):
    def load(self, text):
        (self.source / "presets/case.toml").write_text(text)
        return config.load_preset(self.paths, "case")

    def test_rejects_invalid_presets(self):
        cases = {
            "missing key": NORD.replace('red = "#bf616a"\n', ""),
            "unknown palette key": NORD + 'foo = "#000000"\n',
            "unknown top-level key": 'extra = 1\n' + NORD,
            "short colour": NORD.replace("#2e3440", "#2e344"),
            "uppercase colour": NORD.replace("#2e3440", "#2E3440"),
            "number as colour": NORD.replace('"#2e3440"', "7"),
            "bad variant": NORD.replace('"dark"', '"dim"'),
            "wrong schema": NORD.replace("schema = 1", "schema = 2"),
            "boolean schema": NORD.replace("schema = 1", "schema = true"),
            "unknown role": NORD + '[roles]\naccnt = "red"\n',
            "role to unknown colour": NORD + '[roles]\naccent = "rde"\n',
            "broken TOML": NORD + "[[[",
        }
        for label, text in cases.items():
            with self.subTest(label), self.assertRaises(ConfigError):
                self.load(text)

    def test_the_starting_point_of_the_invalid_cases_is_valid(self):
        self.assertEqual(self.load(NORD).roles, {})
        self.assertEqual(self.load(NORD + '[roles]\naccent = "red"\n').roles, {"accent": "red"})

    def test_line_order_does_not_matter(self):
        head, palette = NORD.split("[palette]\n")
        shuffled = head + "[palette]\n" + "\n".join(sorted(palette.split("\n"))) + "\n"
        self.assertEqual(self.load(shuffled).palette,
                         config.load_preset(self.paths, "nord").palette)

    def test_light_variant_is_part_of_the_schema(self):
        self.assertEqual(self.load(NORD.replace('"dark"', '"light"')).variant, "light")

    def test_bundled_presets_declare_their_variant(self):
        light = {"catppuccin-latte"}
        for name in config.preset_files(self.paths):
            with self.subTest(name):
                text = (REPO / f"theming/presets/{name}.toml").read_text()
                self.assertIn(f'variant = "{"light" if name in light else "dark"}"', text)

    def test_the_variant_matches_the_colours(self):
        for name in config.preset_files(self.paths):
            preset = config.load_preset(self.paths, name)
            brighter = contrast(preset.palette["base"], "#000000") > contrast(preset.palette["text"], "#000000")
            with self.subTest(name):
                self.assertEqual(brighter, preset.variant == "light")

    def test_unknown_theme_and_unsafe_name(self):
        for name in ("nope", "..", "Nord"):
            with self.subTest(name), self.assertRaises(ConfigError):
                config.load_preset(self.paths, name)


class Settings(Sandbox):
    def local(self, text):
        self.write(".config/dotfiles-theme/config.toml", text)
        return config.load_settings(self.paths)

    def fonts(self, settings):
        return config.resolve(config.load_preset(self.paths, "nord"), settings)["fonts"]

    def test_default_font_is_used_for_every_role(self):
        fonts = self.fonts(config.load_settings(self.paths))
        self.assertEqual({font["family"] for font in fonts.values()}, {"JetBrainsMono Nerd Font"})

    def test_one_change_moves_every_role(self):
        fonts = self.fonts(self.local('[fonts]\nfamily = "Other Mono"\nui_size = 14\n'))
        self.assertEqual({font["family"] for font in fonts.values()}, {"Other Mono"})
        self.assertEqual((fonts["ui"]["size"], fonts["mono"]["size"]), (14, 12))

    def test_precedence_is_defaults_then_preset_then_config(self):
        settings = self.local('[icons]\ntheme = "Mine"\n[roles]\naccent = "red"\n')
        self.assertEqual((settings["icons"]["theme"], settings["cursor"]["size"]), ("Mine", 24))
        nord = config.load_preset(self.paths, "nord")
        self.assertIn("accent", nord.roles)
        self.assertEqual(config.resolve(nord, settings)["role"]["accent"], nord.palette["red"])

    def test_every_part_of_the_desktop_can_have_its_own_font(self):
        fonts = self.fonts(self.local('[fonts]\nui_family = "Sans"\ndocument_size = 13\n'))
        self.assertEqual(fonts["ui"], {"family": "Sans", "size": 10})
        self.assertEqual(fonts["document"], {"family": "JetBrainsMono Nerd Font", "size": 13})

    def test_light_themes_use_the_light_icons(self):
        settings = config.load_settings(self.paths)
        for theme, icons in (("nord", "Papirus-Dark"), ("catppuccin-latte", "Papirus-Light")):
            preset = config.load_preset(self.paths, theme)
            self.assertEqual(config.resolve(preset, settings)["icons"]["name"], icons)

    def test_variant_belongs_to_the_theme(self):
        with self.assertRaisesRegex(ConfigError, "part of the theme itself"):
            self.local('[theme]\nname = "nord"\nvariant = "dark"\n')

    def test_the_first_config_file_is_valid_and_equal_to_the_defaults(self):
        defaults = config.load_defaults(self.paths)
        self.assertEqual(self.local(config.initial_config(defaults)), defaults)

    def test_role_override(self):
        settings = self.local('[roles]\naccent = "blue"\nerror = "#ff0000"\n')
        role = config.resolve(config.load_preset(self.paths, "nord"), settings)["role"]
        self.assertEqual((role["accent"], role["error"]), ("#81a1c1", "#ff0000"))

    def test_rejects_invalid_settings(self):
        for text in ('[fonts]\nui_size = "10"\n', "[fonts]\nui_size = 0\n", "[fonts]\nui_size = true\n",
                     '[fonts]\nfamily = "a,b"\n', "[fonts]\nfamily = 'a\"b'\n", '[fonts]\nfoo = 1\n',
                     '[icons]\ntheme = "../x"\n', '[theme]\nname = "relative/x.toml"\n', "schema = 2\n", "[cursor]\nsize = 9999\n", "typo = 1\n",
                     '[adapters.x]\nenabled = "no"\n', '[roles]\naccent = "nope"\n'):
            with self.subTest(text), self.assertRaises(ConfigError):
                self.local(text)

    def test_toml_writer_keeps_every_value_type(self):
        data = {"schema": 1, "adapters": {"x": {"options": {"a": [1, "b"], "c": 1.5, "d": "é\t"}}}}
        path = self.write("x.toml", config.dump_toml(data))
        self.assertEqual(config.read_toml(path), data)

    def test_toml_writer_round_trips(self):
        data = {"schema": 1, "name": 'a "b" \\ c', "fonts": {"size": 9, "ui": {"family": "X"}},
                "adapters": {"qt6": {"enabled": False}}}
        path = self.write("x.toml", config.dump_toml(data))
        self.assertEqual(config.read_toml(path), data)


class Contrast(Sandbox):
    """WCAG AA for normal text. `muted` is left out: it is only for borders and disabled text."""

    def test_every_preset_reaches_aa(self):
        settings = config.load_settings(self.paths)
        self.assertEqual(len(config.preset_files(self.paths)), 10)
        for name in config.preset_files(self.paths):
            role = config.resolve(config.load_preset(self.paths, name), settings)["role"]
            for text, back in config.CONTRAST_PAIRS:
                with self.subTest(f"{name}: {text} on {back}"):
                    self.assertGreaterEqual(contrast(role[text], role[back]), 4.5)

    def test_surfaces_and_states_can_be_told_apart(self):
        """Text contrast says nothing about whether a bar stands out from a window."""
        settings = config.load_settings(self.paths)
        for name in config.preset_files(self.paths):
            preset = config.load_preset(self.paths, name)
            role = config.resolve(preset, settings)["role"]
            steps = {key: lightness(role[key]) - lightness(role["background"]) for key in role}
            order = ("view", "background", "chrome", "card", "raised", "control", "line")
            if preset.variant == "light":
                order = ("line", "control", "chrome", "background", "view")
            for lower, higher in zip(order, order[1:]):
                with self.subTest(f"{name}: {higher} is lighter than {lower}"):
                    if (lower, higher) == ("card", "raised"):  # may be one colour of the palette
                        self.assertGreaterEqual(steps[higher], steps[lower])
                    else:
                        self.assertGreater(steps[higher], steps[lower])
            for key, (low, high) in config.SURFACE_STEPS[preset.variant].items():
                with self.subTest(f"{name}: {key}"):
                    self.assertGreaterEqual(steps[key], low - 0.5)  # rounding to 8 bits
                    self.assertLessEqual(steps[key], high + 0.5)
            for first, second, least in (
                    ("chrome", "background", 4.5), ("control", "background", 7), ("control", "chrome", 2.5),
                    ("line", "chrome", 7), ("line", "raised", 5), ("view_alt", "view", 2),
                    ("selection", "view", 12), ("selection", "view_alt", 10), ("accent", "control", 30),
                    ("disabled", "foreground", 20), ("disabled", "background", 20)):
                with self.subTest(f"{name}: {first} next to {second}"):
                    self.assertGreaterEqual(difference(role[first], role[second]), least)

    def test_steps_keep_a_palette_colour_that_already_fits(self):
        self.assertEqual(step("#303040", "#222230", "#ffffff", 5, 9), "#303040")
        for value in ("#222230", "#101018", "#8080a0"):
            moved = lightness(step(value, "#222230", "#ffffff", 5, 9)) - lightness("#222230")
            self.assertTrue(4.5 <= moved <= 9.5, (value, moved))
        self.assertLess(lightness(step("#222230", "#222230", "#ffffff", -5, -3)), lightness("#222230"))

    def test_the_important_pairs_are_checked(self):
        for pair in (("on_accent", "accent"), ("on_error", "error"), ("on_success", "success"),
                     ("on_warning", "warning"), ("error", "background_alt"),
                     ("success", "background_alt"), ("foreground", "background")):
            self.assertIn(pair, config.CONTRAST_PAIRS)

    def test_poor_contrast_is_reported(self):
        settings = config.merge(config.load_settings(self.paths), {"roles": {"accent": "surface0"}})
        context = config.resolve(config.load_preset(self.paths, "nord"), settings)
        self.assertIn("on_accent on accent", " ".join(config.contrast_warnings(context)))

    def test_adjusted_roles_stay_close_to_the_original_hue(self):
        for name in config.preset_files(self.paths):
            preset = config.load_preset(self.paths, name)
            for role, value in preset.roles.items():
                if value.startswith("#"):
                    old = channels(preset.palette[config.DEFAULT_ROLES[role]])
                    hues = [colorsys.rgb_to_hls(*(c / 255 for c in rgb))[0]
                            for rgb in (old, channels(value))]
                    gap = abs(hues[0] - hues[1])
                    with self.subTest(f"{name}: {role}"):
                        self.assertLess(min(gap, 1 - gap), 0.03)

    def test_readable_only_changes_what_it_must(self):
        self.assertEqual(readable("#ffffff", "#000000"), "#ffffff")
        for value, back in (("#bf616a", "#3b4252"), ("#ffff00", "#ffffff"), ("#808080", "#808080")):
            self.assertGreaterEqual(contrast(readable(value, back), back), 4.5)


class Isolation(unittest.TestCase):
    def test_home_option_refuses_the_real_home(self):
        import os
        import pwd
        real = pwd.getpwuid(os.getuid()).pw_dir
        for path in (real, "/", str(REPO), f"{real}/.config", f"{real}/.config/sub", str(REPO / "x")):
            with self.subTest(path), self.assertRaises(ConfigError):
                Paths.detect(path)


if __name__ == "__main__":
    unittest.main()
