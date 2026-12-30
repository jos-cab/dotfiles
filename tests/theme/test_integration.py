"""The application configs in this repository, and the dotfiles-theme command."""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from support import REPO, needs_jinja

from engine import config
from engine.adapter import load_adapters
from engine.paths import Paths
from engine.render import JinjaRenderer

INCLUDES = {
    "waybar/style.css": '@import "theme.css";', "waybar/dock.css": '@import "theme.css";',
    "mako/config": "include=~/.config/mako/theme", "kitty/kitty.conf": "include theme.conf",
    "zathura/zathurarc": "include theme",
    "hyprland/appearance.lua": 'pcall(require, "theme")',
    "hyprland/environment.lua": 'pcall(require, "theme")',
}


class Configs(unittest.TestCase):
    def test_every_config_includes_the_theme(self):
        for name, line in INCLUDES.items():
            with self.subTest(name):
                self.assertIn(line, (REPO / name).read_text())

    def test_no_colour_or_font_competes_with_the_theme(self):
        files = [n for n in INCLUDES if not n.startswith("hyprland")]
        for name in [*files, "kitty/fonts.conf", "kitty/window.conf"]:
            text = (REPO / name).read_text()
            with self.subTest(name):
                self.assertNotRegex(text, r"#[0-9a-fA-F]{6}\b|font-family|(?m:^font_family|^font_size)")

    @needs_jinja
    def test_waybar_only_uses_colours_that_exist(self):
        # Asked of the template, which also makes readable variants of some colours.
        paths = Paths.detect("/tmp/unused")
        context = config.resolve(config.load_preset(paths, "nord"), config.load_defaults(paths))
        waybar = next(a for a in load_adapters(REPO / "theming/adapters") if a.name == "waybar")
        text = JinjaRenderer().render((waybar.path / "theme.css.j2").read_text(),
                                      {**context, "options": waybar.options}, waybar.filters, "waybar")
        known = {*re.findall(r"@define-color (\w+)", text), "import"}
        for name in ("waybar/style.css", "waybar/dock.css"):
            used = set(re.findall(r"@(\w+)", (REPO / name).read_text()))
            self.assertLessEqual(used, known, name)

    def test_hyprland_only_uses_values_that_exist(self):
        template = (REPO / "theming/adapters/hyprland/theme.lua.j2").read_text()
        for name in ("hyprland/appearance.lua", "hyprland/environment.lua"):
            used = set(re.findall(r"theme\.(\w+)", (REPO / name).read_text())) - {"lua"}
            for value in used:
                self.assertRegex(template, rf"(?m)^    {value} +=", name)

    def test_generated_files_are_not_also_in_the_repository(self):
        for adapter in load_adapters(REPO / "theming/adapters"):
            for link in adapter.link:
                if link.get("root", "config") == "config":
                    path = link["path"].replace("hypr/", "hyprland/")
                    with self.subTest(path):
                        self.assertFalse((REPO / path).exists())


class Command(unittest.TestCase):
    """`dotfiles-theme`, the old name, in front of a stand-in for sys-theme."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="theme-cmd-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        repo = self.home / "a repository"
        (repo / "theming").mkdir(parents=True)
        shutil.copy(REPO / "theme", repo / "theme")
        stub = repo / "theming/sys-theme"
        stub.write_text('#!/usr/bin/env bash\necho "called: $*"\nexit "${CODE:-0}"\n')
        stub.chmod(0o755)
        (self.home / "dotfiles-theme").symlink_to(repo / "theme")

    def run_theme(self, *args, code=0):
        return subprocess.run([str(self.home / "dotfiles-theme"), *args], capture_output=True, text=True,
                              env={"PATH": os.environ["PATH"], "CODE": str(code)}, timeout=30)

    def test_names_and_old_paths(self):
        for argument in ("nord", "themes/nord.conf", "/home/me/dotfiles/themes/nord.conf"):
            self.assertEqual(self.run_theme(argument).stdout, "called: apply nord\n")

    def test_failure_is_passed_on(self):
        self.assertEqual(self.run_theme("nord", code=1).returncode, 1)

    def test_no_arguments_lists_themes(self):
        self.assertIn("called: list", self.run_theme().stdout)


if __name__ == "__main__":
    unittest.main()
