"""The adapters in theming/adapters, and the command line."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import FakeSystem, REPO, needs_gtk_theme, needs_jinja

from engine import color, config
from engine.adapter import load_adapters
from engine.color import FILTERS
from engine.errors import RenderError
from engine.paths import Paths
from engine.plan import build
from engine.render import JinjaRenderer
from engine.system import System

ADAPTERS = load_adapters(REPO / "theming/adapters")
CLI = REPO / "theming/sys-theme"
BUILTIN_FILTERS = {"dictsort", "map", "join", "round"}


def context(theme="nord", home="/tmp/unused"):
    paths = Paths.detect(home)
    settings = config.read_toml(REPO / "theming/settings.toml")
    return paths, settings, config.resolve(config.load_preset(paths, theme), settings)


class Static(unittest.TestCase):
    """Catches most template mistakes without Jinja2."""

    def sources(self):
        for adapter in ADAPTERS:
            yield adapter, "adapter.toml", (adapter.path / "adapter.toml").read_text()
            for item in adapter.render:
                yield adapter, item["template"], (adapter.path / item["template"]).read_text()

    def test_waybar_only_runs_what_the_installer_provides(self):
        installer = (REPO / "install.sh").read_text()
        packages = {"nmtui": "networkmanager", "brave": "brave-bin"}
        commands = []
        for name in ("config.jsonc", "dock.jsonc"):
            text = (REPO / "waybar" / name).read_text()
            commands += re.findall(r'"(?:exec|on-(?:click|scroll)[a-z-]*)":\s*"([^"]+)"', text)
        self.assertGreater(len(commands), 10)
        for command in commands:
            with self.subTest(command):
                program = command.removeprefix("kitty -e ").split()[0]
                if program.startswith("~/.config/waybar/"):
                    script = REPO / "waybar" / program.removeprefix("~/.config/waybar/")
                    self.assertTrue(os.access(script, os.X_OK), script)
                else:
                    self.assertRegex(installer, rf"(?<![\w-]){packages.get(program, program)}(?![\w-])")

    def test_every_reference_exists(self):
        _, _, values = context()
        for adapter, name, text in self.sources():
            known = {**values, "options": adapter.options, "paths": {"current": "", "config": "", "data": "", "adapter": ""}}
            for block in re.findall(r"\{\{(.*?)\}\}|\{%(.*?)%\}", text, re.S):
                for ref in re.findall(r"\b((?:%s)\.\w+(?:\.\w+)?)" % "|".join(known), "".join(block)):
                    with self.subTest(f"{adapter.name}/{name}: {ref}"):
                        value = known
                        for part in ref.split("."):
                            self.assertIn(part, value)
                            value = value[part]
                for used in re.findall(r"\|\s*(\w+)", "".join(block)):
                    with self.subTest(f"{adapter.name}/{name}: filter {used}"):
                        self.assertIn(used, {*FILTERS, *adapter.filters, *BUILTIN_FILTERS})

    def test_no_fixed_colours_or_fonts(self):
        for adapter, name, text in self.sources():
            with self.subTest(f"{adapter.name}/{name}"):
                self.assertNotRegex(text, r"#[0-9a-fA-F]{6}\b")
                self.assertNotRegex(text, r"JetBrains|Noto|Adwaita Sans|Cantarell")

    def test_engine_does_not_mention_any_adapter(self):
        names = "|".join({a.name for a in ADAPTERS} - {"desktop", "cursor"} | {"kvantum", "qt"})
        for path in (REPO / "theming/engine").glob("*.py"):
            with self.subTest(path.name):
                self.assertNotRegex(path.read_text().lower(), rf"\b({names})\b"
                                    if path.name != "system.py" else r"\b(qt|gtk|kvantum)\b")

    def test_qt_palettes_have_one_colour_per_role(self):
        for adapter in (a for a in ADAPTERS if a.name in ("qt5", "qt6")):
            for variant in ("dark", "light"):
                role = context()[2]["role"]
                lines = adapter.filters["qt_palette"](role, variant).split("\n")
                self.assertEqual([line.partition("=")[0] for line in lines],
                                 ["active_colors", "inactive_colors", "disabled_colors"])
                for line in lines:
                    self.assertEqual(len(line.split(",")), 21 if adapter.name == "qt5" else 22)


@needs_jinja
class Rendered(unittest.TestCase):
    """Real templates through real Jinja2."""

    def plan(self, theme="nord", variant=None):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            paths, settings, values = context(theme, home)
            if variant:
                values["theme"]["variant"] = variant
            system = FakeSystem(Path(tmp) / "gsettings.json", programs={a.detect for a in ADAPTERS})
            system.gsettings_get = lambda schema, key: "'{}'"
            for adapter in ADAPTERS:
                if adapter.detect.startswith("~/"):
                    path = home / adapter.detect[2:]
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.touch() if path.suffix else path.mkdir()
            return build(paths, ADAPTERS, settings, values, JinjaRenderer(), system)

    def test_every_preset_renders_completely(self):
        for path in sorted((REPO / "theming/presets").glob("*.toml")):
            with self.subTest(path.stem):
                plan = self.plan(path.stem)
                self.assertEqual(plan.skipped, [])
                for name, text in plan.files.items():
                    self.assertNotRegex(text, r"\{\{|\{%|\{#", name)
                    if name.endswith(".json"):
                        json.loads(text)

    def test_light_variant_renders(self):
        self.assertIn("/adw-gtk3/gtk-3.0", self.plan(variant="light").files["gtk3/theme/gtk.css"])

    def test_qt_palette_is_readable(self):
        for name, count in (("qt5", 21), ("qt6", 22)):
            lines = self.plan().files[f"{name}/palette.conf"].splitlines()
            rows = {k: v.split(", ") for k, v in (l.split("=") for l in lines if "=" in l)}
            self.assertEqual({len(row) for row in rows.values()}, {count})
            colors = ["#" + c[3:] for c in rows["active_colors"]]
            for front, back in ((0, 10), (6, 9), (8, 1)):  # window, text field, button
                self.assertGreater(color.contrast(colors[front], colors[back]), 4.5)

    def test_font_reaches_every_target(self):
        plan = self.plan()
        family = "JetBrainsMono Nerd Font"
        for name in ("kitty/theme.conf", "waybar/theme.css", "mako/theme", "zathura/theme",
                     "wofi/style.css", "imv/config", "hyprland/theme.lua"):
            self.assertIn(family, plan.files[name])
        fonts = [v for _, _, key, _, v in plan.ini if key in ("general", "fixed", "gtk-font-name")]
        fonts += [v for _, key, _, v in plan.gsettings if "font" in key]
        self.assertEqual(len(fonts), 9)
        self.assertTrue(all(family in value for value in fonts))

    def test_changing_the_font_leaves_no_trace_of_the_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths, settings, _ = context("nord", tmp)
            settings = config.merge(settings, {"fonts": {"family": "Other Mono", "ui_size": 17}})
            settings["fonts"]["monospace_size"] = 19
            values = config.resolve(config.load_preset(paths, "nord"), settings)
            system = FakeSystem(Path(tmp) / "g.json", programs={a.detect for a in ADAPTERS})
            system.gsettings_get = lambda schema, key: "'{}'"
            plan = build(paths, ADAPTERS, settings, values, JinjaRenderer(), system)
        text = "\n".join([*plan.files.values(), *(i[4] for i in plan.ini), *(g[3] for g in plan.gsettings)])
        self.assertNotIn("JetBrains", text)
        self.assertGreaterEqual(text.count("Other Mono"), 16)
        self.assertIn("font_size 19", plan.files["kitty/theme.conf"])
        self.assertIn("'Other Mono 17'", text)

    def test_browsers_get_the_accent_of_the_theme(self):
        """Chromium reads the accent from this nested cell; see the gtk3 template."""
        for path in sorted((REPO / "theming/presets").glob("*.toml")):
            role = context(path.stem)[2]["role"]
            files = self.plan(path.stem).files
            for name in ("gtk3/theme/gtk.css", "gtk4/theme/gtk.css"):
                with self.subTest(f"{path.stem}: {name}"):
                    rule = files[name].split("treeview.view treeview.view.cell:selected:focus,")[1]
                    self.assertIn(f"background-color: {role['accent']};\n\tcolor: {role['on_accent']};", rule)

    def test_unselected_browser_tabs_are_readable(self):
        for path in sorted((REPO / "theming/presets").glob("*.toml")):
            strip = context(path.stem)[2]["role"]["tabstrip"]
            for name in ("gtk3/theme/gtk.css", "gtk4/theme/gtk.css"):
                with self.subTest(f"{path.stem}: {name}"):
                    rule = self.plan(path.stem).files[name].split("titlebar:backdrop label.title {")[1]
                    text = re.search(r"color: (#[0-9a-f]{6});", rule)[1]
                    self.assertGreaterEqual(color.contrast(color.mix(text, strip, 0.3), strip), 4.5)

    def test_messages_stay_readable_in_unfocused_gtk3_windows(self):
        for path in sorted((REPO / "theming/presets").glob("*.toml")):
            role = context(path.stem)[2]["role"]
            rule = self.plan(path.stem).files["gtk3/theme/gtk.css"].split("infobar.error > revealer > box:backdrop {")[1]
            with self.subTest(path.stem):
                self.assertEqual(rule.split("}")[0].strip(), f"color: {role['foreground']};")
                for tint in ("accent", "warning", "error"):  # as adw-gtk3 mixes them
                    box = color.mix(role[tint], role["background"], 0.7)
                    self.assertGreaterEqual(color.contrast(role["foreground"], box), 3, tint)

    def test_text_is_readable_in_every_generated_file(self):
        """Contrast of the colours actually written, for every preset."""
        def pairs(files):
            zathura = dict(re.findall(r'set (\S+) "(#\w{6})"', files["zathura/theme"]))
            for key, value in zathura.items():
                if key.endswith("-fg") and key != "highlight-fg":
                    yield f"zathura {key}", value, zathura[key[:-2] + "bg"]
            yield "zathura highlight", zathura["highlight-fg"], zathura["highlight-color"]
            kitty = dict(re.findall(r"^(\w+) +(#\w{6})", files["kitty/theme.conf"], re.M))
            for name in ("active_tab", "inactive_tab", "selection", "mark1", "mark2", "mark3"):
                yield f"kitty {name}", kitty[f"{name}_foreground"], kitty[f"{name}_background"]
            for back in ("removed_bg", "highlight_removed_bg", "added_bg", "highlight_added_bg"):
                yield f"kitty {back}", kitty["foreground"], kitty[back]
            for text, back in (("title_fg", "title_bg"), ("margin_fg", "margin_bg"),
                               ("search_fg", "search_bg"), ("select_fg", "select_bg")):
                yield f"kitty {text}", kitty[text], kitty[back]
            for file in ("gtk3/theme/gtk.css", "gtk4/theme/gtk.css", "libadwaita/libadwaita.css"):
                css = {k.replace("-", "_"): v for k, v in
                       re.findall(r"(?:@define-color |--)([\w-]+):? (#\w{6});", files[file])}
                for key, value in css.items():
                    if key.endswith("_fg_color"):
                        yield f"{file} {key}", value, css[key.replace("_fg_", "_bg_")]
                for text in ("accent", "error", "success", "warning", "destructive"):
                    for back in ("window", "view", "card", "dialog", "popover"):
                        yield f"{file} {text} on {back}", css[f"{text}_color"], css[f"{back}_bg_color"]
            for name in ("qt5", "qt6"):
                row = re.search("active_colors=(.*)", files[f"{name}/palette.conf"])[1].split(", ")
                row = ["#" + c[3:] for c in row]
                for front, back in ((0, 10), (6, 9), (8, 1), (13, 12), (14, 9), (15, 9), (19, 18), (20, 9)):
                    yield f"{name} {front} on {back}", row[front], row[back]

        for path in sorted((REPO / "theming/presets").glob("*.toml")):
            for label, text, back in pairs(self.plan(path.stem).files):
                with self.subTest(f"{path.stem}: {label}"):
                    self.assertGreaterEqual(color.contrast(text, back), 4.5)

    def test_template_errors_name_the_place(self):
        renderer = JinjaRenderer()
        for text, message in (("a\n{{ role.nope }}", "nope"), ("a\n{% if %}", "x.j2:2"),
                              ("{{ {}.x.y }}", "no attribute"), ("{{ 1 / 0 }}", "division"),
                              ("{{ 'red' | bare }}", "not a #rrggbb")):
            with self.subTest(text), self.assertRaisesRegex(RenderError, re.escape(message)):
                renderer.render(text, {"role": {}}, {}, "x.j2")

    def test_generated_lua_parses(self):
        if not shutil.which("luac"):
            self.skipTest("needs luac")
        subprocess.run(["luac", "-p", "-"], input=self.plan().files["hyprland/theme.lua"],
                       text=True, check=True)

    def test_discord_and_spotify_are_readable_in_every_preset(self):
        design = next(a for a in ADAPTERS if a.name == "spicetify").filters["design"]
        for path in sorted((REPO / "theming/presets").glob("*.toml")):
            values = context(path.stem)[2]
            d = design(values["role"], values["theme"]["variant"])
            planes = [d[name] for name in ("desk", "side", "main", "raised", "float")]
            with self.subTest(path.stem):
                for text in ("strong", "text", "dim", "faint", "link", "accent_text", "red_text", "green_text",
                             "yellow_text", "blue_text"):
                    for plane in planes[1:]:
                        self.assertGreaterEqual(color.contrast(d[text], plane), 4.5, f"{text} on {plane}")
                for fill in ("accent", "red", "green", "yellow", "blue"):
                    self.assertGreaterEqual(color.contrast(d[f"on_{fill}"], d[fill]), 4.5, fill)
                self.assertGreaterEqual(len(set(planes)), 4)
                self.assertGreater(color.contrast(d["text"], d["main"]), color.contrast(d["dim"], d["main"]))
                self.assertGreater(color.contrast(d["dim"], d["main"]), color.contrast(d["faint"], d["main"]))

    def test_discord_theme_is_complete_and_local(self):
        for preset in ("solitary-massif", "catppuccin-latte"):
            css = self.plan(preset).files["betterdiscord/dotfiles.theme.css"]
            self.assertTrue(css.startswith("/**\n * @name Dotfiles\n"))  # what BetterDiscord looks for
            self.assertNotRegex(css, r"@import|url\(|https?:")
            self.assertEqual(css.count("{"), css.count("}"))
            for ramp in ("neutral", "blurple", "red-new", "green-new", "yellow-new", "blue-new"):
                self.assertEqual(len(re.findall(rf"--{ramp}-\d+-hsl:", css)), 200)  # both modes

    def test_discord_theme_stays_on_when_the_preset_changes(self):
        """BetterDiscord switches a theme off if its file, here a link, is replaced."""
        links = [plan.links for plan in (self.plan("nord"), self.plan("dracula"))]
        targets = {new.partition("/dotfiles-theme/")[2] for items in links for path, _, new in items if path.endswith("dotfiles.theme.css")}
        self.assertEqual(len(targets), 1)
        self.assertTrue(targets.pop().startswith("current/"))


class CommandLine(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="theme-cli-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)

    def run_cli(self, *args, **env):
        self.assertTrue(args[0] in ("--home", "--help"), "tests must never reach the real desktop")
        return subprocess.run([sys.executable, str(CLI), *args], env={**os.environ, **env},
                              capture_output=True, text=True, timeout=30)

    CONFIG = "# mine\n[theme]\nname = 'nord'   # favourite\n\n[fonts]\nui_size = 11 # small screen\n"

    def config(self, text=None):
        path = self.home / ".config/dotfiles-theme/config.toml"
        if text is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        return path.read_text() if path.exists() else None

    def cli(self, *args, code=0):
        result = self.run_cli("--home", str(self.home), *args)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    @needs_jinja
    @needs_gtk_theme
    def test_set_applies_at_once_and_keeps_everything_else(self):
        self.config(self.CONFIG)
        self.cli("apply")
        self.assertEqual(self.config(), self.CONFIG)
        self.assertIn("applied nord", self.cli("set", "font.monospace_size", "15"))
        self.assertEqual(self.config(), self.CONFIG + "monospace_size = 15\n")
        self.assertIn("font_size 15", (self.home / ".config/kitty/theme.conf").read_text()
                      if shutil.which("kitty") else "font_size 15")
        self.cli("set", "font.ui_size", "9")
        self.assertIn("ui_size = 9 # small screen", self.config())
        self.cli("rollback")
        self.cli("rollback")
        self.assertEqual(self.config(), self.CONFIG)

    @needs_jinja
    @needs_gtk_theme
    def test_apply_stores_the_theme_and_keeps_everything_else(self):
        self.config(self.CONFIG)
        self.cli("apply", "dracula")
        self.assertEqual(self.config(), self.CONFIG.replace("'nord'", '"dracula"'))
        self.assertIn("dracula (dark)", self.cli("current"))

    @needs_jinja
    @needs_gtk_theme
    def test_refused_settings_change_nothing(self):
        self.config(self.CONFIG)
        self.cli("apply")
        for args in (("font.ui_size", "big"), ("font.ui_size", "900"), ("accent", "nope"),
                     ("icons", "No-Such-Icons"), ("cursor", "Qogir"), ("font.family", "No Such Font")):
            with self.subTest(args):
                before = self.cli("current")
                self.cli("set", *args, code=1)
                self.assertEqual((self.config(), self.cli("current")), (self.CONFIG, before))

    @needs_jinja
    @needs_gtk_theme
    def test_hand_edits_are_checked_and_used_by_apply(self):
        self.config("[theme]\nname = 'nord'\n[fonts]\nui_sise = 3\n")
        self.assertIn("unknown keys: ui_sise", self.cli("apply", code=1))
        self.assertFalse((self.home / ".local/state/dotfiles-theme/current").exists())
        self.config("[theme]\nname = 'catppuccin-latte'\n")
        self.assertIn("applied catppuccin-latte", self.cli("apply"))
        gtk = (self.home / ".config/gtk-3.0/settings.ini").read_text()
        self.assertIn("gtk-application-prefer-dark-theme=0", gtk)
        self.assertIn("gtk-icon-theme-name=Papirus-Light", gtk)

    @needs_jinja
    @needs_gtk_theme
    def test_without_a_config_one_is_created_and_rollback_removes_it(self):
        self.cli("apply", "nord")
        self.assertIn('name = "nord"', self.config())
        self.cli("rollback", "--to-none")
        self.assertIsNone(self.config())

    @needs_jinja
    @needs_gtk_theme
    def test_a_theme_file_can_be_used_by_path(self):
        file = self.home / "mine.toml"
        file.write_text((REPO / "theming/presets/nord.toml").read_text())
        self.cli("apply", str(file))
        self.assertIn(f'name = "{file}"', self.config())
        self.assertIn("applied mine", self.cli("set", "font.ui_size", "12"))

    def test_missing_jinja_is_explained(self):
        # -S hides installed packages, so this works whether or not Jinja2 is there.
        for command in ("apply", "diff", "check"):
            result = subprocess.run([sys.executable, "-S", str(CLI), "--home", str(self.home), command, "nord"],
                                    capture_output=True, text=True, timeout=30)
            with self.subTest(command):
                self.assertEqual(result.returncode, 1)
                self.assertIn("python-jinja", result.stdout + result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_check_finds_launchers_that_force_a_theme(self):
        """Such a launcher in ~/.local/share/applications wins over the one of the system."""
        with tempfile.TemporaryDirectory() as home:
            launchers = Path(home) / ".local/share/applications"
            launchers.mkdir(parents=True)
            for name, command in (("bad", "env GTK_THEME=Other:dark notes %f"), ("good", "notes %f"),
                                  ("similar", "env MY_GTK_THEME=x notes")):
                (launchers / f"{name}.desktop").write_text(f"[Desktop Entry]\nExec={command}\n")
            output = self.run_cli("--home", home, "check", "nord").stdout
            self.assertIn("bad.desktop sets GTK_THEME", output)
            self.assertNotIn("good.desktop", output)
            self.assertNotIn("similar.desktop", output)

    def test_matugen_is_optional(self):
        home, no_programs = ("--home", str(self.home)), {"PATH": "/nonexistent"}
        image = self.home / "a.png"
        image.write_bytes(b"x")
        result = self.run_cli(*home, "generate", str(image), "--name", "wall", **no_programs)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Arch package: matugen", result.stderr)
        self.assertEqual(self.run_cli(*home, "list", **no_programs).stdout.count(" dark"), 9)
        self.assertIn("note: matugen", self.run_cli(*home, "check", "nord", **no_programs).stdout)

    def test_one_broken_generated_theme_does_not_hide_the_rest(self):
        palettes = self.home / ".local/share/dotfiles-theme/palettes"
        palettes.mkdir(parents=True)
        (palettes / "bad.toml").write_text("schema = 1\n")
        result = self.run_cli("--home", str(self.home), "list")
        self.assertEqual((result.returncode, result.stdout.count(" dark")), (0, 9))
        self.assertIn("bad.toml", result.stderr)

    def test_readme_lists_the_real_commands(self):
        readme = (REPO / "theming/README.md").read_text()
        documented = set(re.findall(r"^sys-theme (\w+)", readme, re.M))
        actual = re.search(r"\{([\w,]+)\}", self.run_cli("--help").stdout)[1]
        self.assertEqual(documented, set(actual.split(",")))
        for role in config.DEFAULT_ROLES:
            self.assertIn(f"`{role}`", readme)

    @needs_jinja
    @needs_gtk_theme
    def test_whole_cycle_with_the_shipped_adapters(self):
        """Real command line, templates and gsettings, in a temporary home."""
        settings = self.home / ".config/gtk-3.0/settings.ini"
        settings.parent.mkdir(parents=True)
        settings.write_text("[Settings]\ngtk-font-name=Mine 9\ngtk-xft-dpi=98304\n")

        def snapshot():
            skip = ("generations", "journals", "lock", "glib-2.0", "dconf")
            return {str(p): p.read_bytes() for p in self.home.rglob("*")
                    if p.is_file() and not any(part in p.parts for part in skip)}

        def run(*args):
            result = self.run_cli("--home", str(self.home), *args)
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout

        states = [snapshot()]
        run("apply", "nord")
        states.append(snapshot())
        self.assertIn(b"gtk-xft-dpi=98304", states[1][str(settings)])
        run("apply", "dracula")
        self.assertIn("applied dracula", run("set", "font.ui_size", "13"))  # keeps the active theme
        self.assertIn(b"Nerd Font 13", snapshot()[str(settings)])
        self.assertIn("already active", run("apply"))
        self.assertEqual(run("diff"), "")
        run("rollback")
        self.assertIn("nord", run("rollback"))
        self.assertEqual(snapshot(), states[1])
        refused = self.run_cli("--home", str(self.home), "rollback")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("--to-none", refused.stderr)
        self.assertEqual(snapshot(), states[1])
        self.assertIn("none", run("rollback", "--to-none"))
        self.assertEqual(snapshot(), states[0])


@needs_jinja
class Brave(unittest.TestCase):
    """The script that chooses Brave's colour scale, on made-up profiles."""
    SCRIPT = REPO / "theming/adapters/brave/refresh"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)

    def profile(self, name, theme=None, system_theme=1):
        path = self.directory / name / "Preferences"
        path.parent.mkdir()
        path.write_text(json.dumps({"extensions": {"theme": {"system_theme": system_theme}}, "keep": ["\u00e1", 1.5],
                                    "browser": {"other": 1, **({"theme": theme} if theme else {})}}))
        return path

    def run_script(self):
        return subprocess.run([sys.executable, str(self.SCRIPT), str(self.directory)],
                              capture_output=True, text=True, timeout=30)

    def variant(self, path):
        return json.loads(path.read_text())["browser"].get("theme", {}).get("color_variant2")

    def test_only_profiles_with_the_gtk_theme_and_no_own_choice_change(self):
        plain, default = self.profile("Default"), self.profile("Profile 1", {"is_dark": True, "color_variant2": 1})
        chosen, not_gtk = self.profile("Profile 2", {"color_variant2": 4}), self.profile("Profile 3", None, 0)
        for _ in range(2):
            self.assertEqual(self.run_script().returncode, 0)
            self.assertEqual([self.variant(p) for p in (plain, default, chosen, not_gtk)], [2, 2, 4, None])
        data = json.loads(default.read_text())
        self.assertEqual((data["keep"], data["browser"]["theme"]["is_dark"], data["browser"]["other"]),
                         (["\u00e1", 1.5], True, 1))
        self.assertEqual(plain.stat().st_mode & 0o777, 0o600)

    def test_an_open_browser_is_left_alone(self):
        path = self.profile("Default")
        before = path.read_text()
        browser = subprocess.Popen(["bash", "-c", "sleep 30; : brave"])
        self.addCleanup(browser.wait)
        self.addCleanup(browser.kill)
        (self.directory / "SingletonLock").symlink_to(f"host-{browser.pid}")
        result = self.run_script()
        self.assertIn("Brave is open", result.stderr)
        self.assertEqual((result.returncode, path.read_text()), (1, before))
        (self.directory / "SingletonLock").unlink()
        (self.directory / "SingletonLock").symlink_to("host-999999999")  # left by a crash
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual(self.variant(path), 2)
        (self.directory / "SingletonLock").unlink()
        self.assertEqual(self.run_script().stderr, "")


@needs_gtk_theme
class RealToolkits(unittest.TestCase):
    """The programs themselves read what was generated. No window is opened."""

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="theme-real-")
        cls.addClassCleanup(temporary.cleanup)
        cls.home = Path(temporary.name)
        subprocess.run([sys.executable, str(CLI), "--home", str(cls.home), "apply", "nord"],
                       check=True, capture_output=True, timeout=30)

    def test_gtk_accepts_every_stylesheet(self):
        script = """
import sys, gi
gi.require_version("Gtk", sys.argv[1])
from gi.repository import Gtk
errors = []
provider = Gtk.CssProvider()
provider.connect("parsing-error", lambda _, section, error: errors.append(error.message))
try:
    provider.load_from_path(sys.argv[2])
except Exception as error:
    errors.append(str(error))
sys.exit("\\n".join(errors[:5]) if errors else 0)
"""
        theme = self.home / ".local/share/themes/dotfiles-nord"
        broken = self.home / "broken.css"
        broken.write_text("window { color: @nope nope; }")
        for version, path, ok in (("3.0", theme / "gtk-3.0/gtk.css", True),
                                  ("4.0", theme / "gtk-4.0/gtk.css", True),
                                  ("4.0", self.home / ".config/gtk-4.0/dotfiles-libadwaita.css", True),
                                  ("3.0", broken, False), ("4.0", broken, False)):
            result = subprocess.run([sys.executable, "-c", script, version, str(path)],
                                    capture_output=True, text=True, timeout=30)
            if "No module named 'gi'" in result.stderr or "not available" in result.stderr:
                self.skipTest("needs python-gobject")
            with self.subTest(f"{version} {path.name}"):
                self.assertEqual(result.returncode == 0, ok, result.stderr)

    def test_browsers_can_tell_the_open_tab_from_the_strip(self):
        """What Chromium asks GTK for: the strip with either title bar, and the open tab."""
        script = """
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
provider = Gtk.CssProvider()
provider.load_from_path(sys.argv[1])
def background(*nodes):
    path = Gtk.WidgetPath()
    for name, classes, state in nodes:
        path.append_type(Gtk.Widget)
        path.iter_set_object_name(-1, name)
        path.iter_set_state(-1, state)
        for item in classes:
            path.iter_add_class(-1, item)
    context = Gtk.StyleContext()
    context.set_path(path)
    context.set_state(nodes[-1][2])
    context.add_provider(provider, 900)
    colour = context.get_property("background-color", nodes[-1][2])
    return "#" + "".join(f"{round(c * 255):02x}" for c in (colour.red, colour.green, colour.blue))
normal, backdrop = Gtk.StateFlags.NORMAL, Gtk.StateFlags.BACKDROP
window = ("window", ["background"], normal)
print(background(window), *(background(window, (name, classes, state)) for state in (normal, backdrop)
      for name, classes in (("menubar", []), ("headerbar", ["header-bar", "titlebar"]))),
      background(window, ("box", [], normal), ("menubar", [], normal)))
"""
        for theme in ("nord", "solitary-massif", "catppuccin-latte"):
            with self.subTest(theme), tempfile.TemporaryDirectory() as home:
                subprocess.run([sys.executable, str(CLI), "--home", home, "apply", theme],
                               check=True, capture_output=True, timeout=30)
                css = f"{home}/.local/share/themes/dotfiles-{theme}/gtk-3.0/gtk.css"
                result = subprocess.run([sys.executable, "-W", "ignore", "-c", script, css],
                                        capture_output=True, text=True, timeout=30)
                if "No module named 'gi'" in result.stderr or "not available" in result.stderr:
                    self.skipTest("needs python-gobject and GTK3")
                role = context(theme)[2]["role"]
                *browser, application = result.stdout.split()
                self.assertEqual(browser, [role["background"]] + [role["tabstrip"]] * 4, result.stderr)
                self.assertNotEqual(application, role["tabstrip"])

    def test_gtk4_uses_the_theme_when_dark_or_light_is_preferred(self):
        """GTK does not say so when it cannot find a theme: ask which colour it ends up with."""
        script = """
import sys, gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk
if Gtk.init_check():
    settings = Gtk.Settings.get_default()
    if hasattr(settings.props, "gtk_interface_color_scheme"):  # GTK 4.20; the portal sets it in a session
        settings.props.gtk_interface_color_scheme = getattr(Gtk.InterfaceColorScheme, sys.argv[1])
        name = settings.props.gtk_theme_name
        settings.props.gtk_theme_name = "Default"
        settings.props.gtk_theme_name = name
    print(Gtk.Window().get_style_context().lookup_color("theme_bg_color")[1].to_string())
"""
        if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
            self.skipTest("needs a display")
        for theme, scheme, expected in (("nord", "DARK", "rgb(46,52,64)"),
                                        ("catppuccin-latte", "LIGHT", "rgb(239,241,245)")):
            with self.subTest(theme), tempfile.TemporaryDirectory() as home:
                subprocess.run([sys.executable, str(CLI), "--home", home, "apply", theme],
                               check=True, capture_output=True, timeout=30)
                env = {**os.environ, "HOME": home, "XDG_CONFIG_HOME": f"{home}/.config",
                       "XDG_DATA_HOME": f"{home}/.local/share", "GSETTINGS_BACKEND": "keyfile",
                       "GDK_DEBUG": "no-portals"}
                env.pop("GTK_THEME", None)
                result = subprocess.run([sys.executable, "-W", "ignore", "-c", script, scheme], env=env,
                                        capture_output=True, text=True, timeout=30)
                if "No module named 'gi'" in result.stderr or "not available" in result.stderr:
                    self.skipTest("needs python-gobject and GTK4")
                self.assertEqual(result.stdout.strip(), expected, result.stderr)

    @unittest.skipUnless(shutil.which("kitty"), "needs kitty")
    def test_kitty_reads_colours_and_font(self):
        code = ("import sys; from kitty.config import load_config; bad = []; "
                "o = load_config(sys.argv[-1], accumulate_bad_lines=bad); "
                "print(len(bad), o.background.as_sharp, o.font_family.family, o.font_size)")
        result = subprocess.run(["kitty", "+runpy", code, str(self.home / ".config/kitty/theme.conf")],
                                env={**os.environ, "HOME": str(self.home)},
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.stdout.strip(), "0 #2e3440 JetBrainsMono Nerd Font 12.0", result.stderr)


@unittest.skipUnless(shutil.which("gsettings"), "needs gsettings")
class IsolatedGsettings(unittest.TestCase):
    def test_a_separate_home_never_reaches_the_session(self):
        schema, key = "org.gnome.desktop.interface", "icon-theme"
        with tempfile.TemporaryDirectory() as tmp:
            system = System(Paths.detect(tmp))
            for name in ("DBUS_SESSION_BUS_ADDRESS", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR"):
                self.assertNotIn(name, system.env)
            before = subprocess.run(["gsettings", "get", schema, key], capture_output=True, text=True)
            system.gsettings_set(schema, key, "'theme-test-value'")
            self.assertEqual(system.gsettings_get(schema, key), "'theme-test-value'")
            after = subprocess.run(["gsettings", "get", schema, key], capture_output=True, text=True)
            self.assertEqual(before.stdout, after.stdout)
            self.assertIsNone(system.reload(["false"], [0]))


if __name__ == "__main__":
    unittest.main()
