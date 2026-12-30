"""Shared fixtures. Nothing here touches the real home or session."""
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPO / "theming"))

from engine.config import load_defaults, load_preset, load_settings, resolve  # noqa: E402
from engine.adapter import load_adapters  # noqa: E402
from engine.color import FILTERS  # noqa: E402
from engine.errors import RenderError, ThemeError  # noqa: E402
from engine.paths import Paths  # noqa: E402
from engine.plan import build, plan_config  # noqa: E402
from engine.transaction import Transactions  # noqa: E402

needs_jinja = unittest.skipUnless(importlib.util.find_spec("jinja2"),
                                  "needs python-jinja, which is not installed")
needs_gtk_theme = unittest.skipUnless(Path("/usr/share/themes/adw-gtk3-dark").exists(),
                                      "needs adw-gtk-theme, which is not installed")


class StubRenderer:
    """Replaces `{{ a.b.c }}` and `{{ a.b | filter }}` so the engine is testable without Jinja2."""

    def render(self, text, context, filters, where):
        def replace(match):
            value = context
            for part in match[1].split("."):
                try:
                    value = value[part]
                except (KeyError, TypeError):
                    raise RenderError(f"{where}: {match[1]} is undefined") from None
            if match[2]:
                value = {**FILTERS, **filters}[match[2]](value)
            return str(value)
        return re.sub(r"\{\{ ([\w.]+)(?: \| (\w+))? \}\}", replace, text)


class FakeSystem:
    """gsettings kept in a JSON file, so state survives a killed process."""

    def __init__(self, store, fail_on=None, programs=()):
        self.store, self.fail_on, self.programs, self.reloaded = store, fail_on, programs, []
        if not store.exists():
            store.write_text(json.dumps({"icon-theme": "'old-icons'", "cursor-size": "24"}))

    def gsettings_get(self, schema, key):
        return json.loads(self.store.read_text())[key]

    def gsettings_set(self, schema, key, value):
        if key == self.fail_on:
            self.fail_on = None
            raise ThemeError("injected failure")
        self.store.write_text(json.dumps({**json.loads(self.store.read_text()), key: value}))

    def reload(self, command, ok_codes, timeout=10):
        self.reloaded.append(command)

    def which(self, name):
        return name in self.programs


DEMO = """
schema = 1
description = "test adapter"
[options]
style = "Fusion"
[[render]]
template = "colors.j2"
output = "colors.conf"
[[link]]
path = "demo/theme.conf"
to = "colors.conf"
[[link]]
root = "data"
path = "themes/{{ theme.id }}/demo"
to = "colors.conf"
pin = "generation"
[[ini]]
file = "demo/app.conf"
[ini.set.Look]
scheme = "{{ paths.current }}/colors.conf"
icons = "{{ icons.name }}"
[ini.set.New]
style = "{{ options.style }}"
[[ini]]
file = "fresh/new.conf"
[ini.set.Look]
icons = "{{ icons.name }}"
[[json]]
file = "demo/settings.json"
[json.set]
"look.theme" = '"{{ theme.id }}"'
size = "{{ fonts.ui.size }}"
[[json]]
file = "fresh/new.json"
[json.set]
theme = '"{{ theme.id }}"'
[[css_import]]
file = "demo/user.css"
name = "colors.css"
[[css_import]]
file = "fresh/new.css"
name = "colors.css"
[[gsettings]]
schema = "org.example"
key = "icon-theme"
value = "{{ icons.name }}"
[[gsettings]]
schema = "org.example"
key = "cursor-size"
value = "{{ cursor.size }}"
type = "int"
[[reload]]
command = ["demo", "reload"]
"""
USER_CONF = "# mine\n[Look]\nicons=user-icons\nkeep = this\n\n[Other]\na=1"

USER_JSON = '{\n\t// mine\n\t"look.theme": "Own", /* why */\n\t"keep": {"look.theme": [1, 2]},\n}\n'
USER_CSS = "/* mine */\nbutton { color: red; }\n"


class Sandbox(unittest.TestCase):
    """A temporary home and a private copy of the sources with one demo adapter."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="theme-test-")
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name).resolve()
        self.make(self.tmp)

    def make(self, tmp):
        self.home, self.source = tmp / "home", tmp / "source"
        self.home.mkdir()
        (self.source / "presets").mkdir(parents=True)
        for path in (REPO / "theming/presets").glob("*.toml"):
            (self.source / "presets" / path.name).write_text(path.read_text())
        (self.source / "settings.toml").write_text((REPO / "theming/settings.toml").read_text())
        self.adapter("demo", DEMO, {"colors.j2": "bg={{ role.background }} accent={{ role.accent }}\n"})
        self.paths = self.detect()
        self.write(".config/demo/app.conf", USER_CONF)
        self.write(".config/demo/settings.json", USER_JSON)
        self.write(".config/demo/user.css", USER_CSS)
        self.system = FakeSystem(tmp / "gsettings.json")

    def detect(self):
        base = Paths.detect(self.home)
        return Paths(base.home, base.config, base.data, base.state, base.live, self.source)

    def adapter(self, name, manifest, templates=None):
        directory = self.source / "adapters" / name
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "adapter.toml").write_text(manifest)
        for file, text in (templates or {}).items():
            (directory / file).write_text(text)
        return directory

    def write(self, name, text):
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def plan(self, theme="nord", renderer=None, settings=None):
        settings = settings or load_settings(self.paths)
        context = resolve(load_preset(self.paths, theme), settings)
        plan = build(self.paths, load_adapters(self.source / "adapters"), settings, context,
                     renderer or StubRenderer(), self.system, self.transactions().wanted())
        plan.config = plan_config(self.paths, load_defaults(self.paths), [("theme", "name", theme)])
        return plan

    def transactions(self):
        return Transactions(self.paths, self.system)

    def apply(self, theme="nord", **kwargs):
        transactions = self.transactions()
        with transactions.lock():
            messages = transactions.recover()
            changed, _ = transactions.apply(self.plan(theme, **kwargs))
        return changed, messages

    def rollback(self):
        transactions = self.transactions()
        with transactions.lock():
            active, kept, _ = transactions.rollback()
        return active, kept

    def state(self):
        """Everything outside the engine's own directory, plus the active generation."""
        found = {"current": self.transactions().store.current_id(),
                 "gsettings": json.loads(self.system.store.read_text())}
        for path in sorted(self.home.rglob("*")):
            if path == self.paths.state or self.paths.state in path.parents:
                continue
            name = str(path.relative_to(self.home))
            if path.is_symlink():
                found[name] = f"-> {path.readlink()}"
            elif path.is_dir():
                if path not in self.paths.state.parents:
                    found[name] = "dir"
            else:
                found[name] = path.read_text()
        return found
