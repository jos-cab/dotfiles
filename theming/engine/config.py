"""Presets and settings: loading, validation and layering."""
import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import color
from .errors import ConfigError

PALETTE_KEYS = (
    "base", "mantle", "crust", "surface0", "surface1", "surface2",
    "text", "subtext0", "subtext1", "overlay0", "rosewater", "flamingo",
    "pink", "mauve", "red", "maroon", "peach", "yellow",
    "green", "teal", "sky", "sapphire", "blue", "lavender",
)
DEFAULT_ROLES = {
    "background": "base", "background_alt": "mantle", "background_deep": "crust",
    "surface": "surface0", "surface_hover": "surface1", "border": "surface0",
    "foreground": "text", "foreground_dim": "subtext0", "muted": "overlay0",
    "accent": "mauve", "on_accent": "base", "link": "blue",
    "error": "red", "on_error": "base", "success": "green", "on_success": "base",
    "warning": "yellow", "on_warning": "base", "info": "blue", "cursor": "rosewater",
}
# Surfaces and states, derived so that every palette gets the same hierarchy.
# A role, or (role, other, weight): `weight` of `other` blended into `role`.
# In dark themes raised surfaces get lighter; in light ones content is lightest.
DERIVED_ROLES = {
    "dark": {
        "view": "background_alt", "chrome": ("background", "surface", 0.5), "card": "surface",
        "raised": "surface", "control": ("background", "foreground", 0.12),
        "tabstrip": "background_deep",
        "line": ("background", "foreground", 0.20),
    },
    "light": {
        "view": ("background", "#ffffff", 0.65), "chrome": "background_alt", "card": "view",
        "raised": "view", "control": ("background", "foreground", 0.10),
        "tabstrip": "background_deep",
        "line": ("background", "foreground", 0.20),
    },
}
for _roles in DERIVED_ROLES.values():
    _roles.update({
        "disabled": ("background", "foreground", 0.5),
        "selection": ("view", "accent", 0.28), "view_alt": ("view", "foreground", 0.04),
    })
# How far each surface is from the background, in L*. A palette's own colour is kept when
# it falls inside, and moved to the nearest end when not. The steps are those of Adwaita:
# dark view -2.5, header bar +5.7, card +8.4, menu +9.4; light view +1.7, header bar -5.2.
# The strip behind browser tabs is darker instead, so that the open tab is the lightest.
SURFACE_STEPS = {
    "dark": {"view": (-4.5, -2.5), "chrome": (5.5, 7.5), "card": (7.5, 9.5), "raised": (9, 11.5),
             "control": (10, 13), "line": (15, 20), "tabstrip": (-8.5, -7)},
    "light": {"view": (1.7, 4), "chrome": (-7, -5), "card": (1.7, 4), "raised": (1.7, 4),
              "control": (-9.5, -7.5), "line": (-18, -13), "tabstrip": (-10.5, -9)},
}
# (text, background) combinations that templates rely on.
CONTRAST_PAIRS = (
    *(("foreground", back) for back in ("view", "chrome", "card", "raised", "control", "selection", "tabstrip")),
    *(("foreground_dim", back) for back in ("view", "chrome", "card")),
    *(("foreground", back) for back in
      ("background", "background_alt", "background_deep", "surface", "surface_hover")),
    *(("foreground_dim", back) for back in ("background", "background_alt", "surface")),
    *((f"on_{fill}", fill) for fill in ("accent", "error", "success", "warning")),
    *((text, back) for text in ("accent", "link", "error", "success", "warning", "info", "cursor")
      for back in ("background", "background_alt")),
)
VARIANTS = ("dark", "light")
FONT_KEYS = ("family", "ui_size", "monospace_size", "ui_family", "document_family", "document_size",
             "monospace_family")
NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
# These values end up inside CSS, INI, Lua and GVariant strings.
UNSAFE = re.compile(r"[\"'\\\x00-\x1f\x7f;{}<>]")


def read_toml(path):
    try:
        return tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"{path}: file not found") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path}: {error}") from None


def check_keys(where, table, allowed, required=()):
    if not isinstance(table, dict):
        raise ConfigError(f"{where}: expected a table")
    unknown = sorted(set(table) - set(allowed))
    missing = sorted(set(required) - set(table))
    if unknown:
        raise ConfigError(f"{where}: unknown keys: {', '.join(unknown)}")
    if missing:
        raise ConfigError(f"{where}: missing keys: {', '.join(missing)}")


def check_schema(where, table):
    if type(table.get("schema")) is not int or table["schema"] != 1:
        raise ConfigError(f"{where}: schema must be 1")


def check_text(where, value, extra=""):
    if (not isinstance(value, str) or not value.strip() or UNSAFE.search(value)
            or any(char in value for char in extra)):
        raise ConfigError(f"{where}: invalid text {value!r}")


def check_size(where, value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ConfigError(f"{where}: expected a whole number from {low} to {high}, got {value!r}")


def check_roles(where, roles):
    check_keys(where, roles, (*DEFAULT_ROLES, *DERIVED_ROLES["dark"]))
    for role, value in roles.items():
        if value not in PALETTE_KEYS and not (isinstance(value, str) and color.HEX.fullmatch(value)):
            raise ConfigError(f"{where}.{role}: expected a palette key or #rrggbb, got {value!r}")


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    variant: str
    palette: dict
    roles: dict = field(default_factory=dict)
    apps: dict = field(default_factory=dict)

    @classmethod
    def parse(cls, preset_id, data, where):
        check_keys(where, data, ("schema", "name", "variant", "palette", "roles", "apps", "source"),
                   ("schema", "name", "variant", "palette"))
        check_schema(where, data)
        check_text(f"{where}: name", data["name"])
        if data["variant"] not in VARIANTS:
            raise ConfigError(f"{where}: variant must be one of {', '.join(VARIANTS)}")
        check_keys(f"{where}: palette", data["palette"], PALETTE_KEYS, PALETTE_KEYS)
        for key, value in data["palette"].items():
            if not isinstance(value, str) or not color.HEX.fullmatch(value):
                raise ConfigError(f"{where}: palette.{key}: expected lowercase #rrggbb, got {value!r}")
        check_roles(f"{where}: roles", data.get("roles", {}))
        apps = data.get("apps", {})
        if not isinstance(apps, dict):
            raise ConfigError(f"{where}: apps: expected a table")
        for app, value in apps.items():
            check_text(f"{where}: apps.{app}", value)
        palette = {key: data["palette"][key] for key in PALETTE_KEYS}
        return cls(preset_id, data["name"], data["variant"], palette, data.get("roles", {}), apps)


def parse_legacy(text, where):
    """Read a themes/*.conf palette by key name instead of by line position."""
    palette = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        key, sep, value = (part.strip() for part in line.partition("="))
        if not sep or key in palette:
            raise ConfigError(f"{where}:{number}: malformed or duplicate entry")
        palette[key] = "#" + value.lstrip("#").lower()
    return palette


def preset_files(paths):
    found = {}
    for directory in (paths.user_presets, paths.source / "presets"):  # bundled ones win
        for path in sorted(directory.glob("*.toml")):
            found[path.stem] = path
    return dict(sorted(found.items()))


def load_preset(paths, ref):
    if "/" in ref or ref.endswith((".conf", ".toml")):
        path = Path(ref).expanduser()
        preset_id = path.stem.lower()
    else:
        path, preset_id = preset_files(paths).get(ref), ref
        if path is None:
            raise ConfigError(f"unknown theme {ref!r}; run 'list' to see the available ones")
    if not NAME.fullmatch(preset_id):
        raise ConfigError(f"invalid theme name {preset_id!r}")
    if path.suffix == ".conf":
        try:
            palette = parse_legacy(path.read_text(encoding="utf-8"), path)
        except (OSError, UnicodeDecodeError) as error:
            raise ConfigError(f"{path}: {error}") from None
        data = {"schema": 1, "name": preset_id, "variant": "dark", "palette": palette}
    else:
        data = read_toml(path)
    return Preset.parse(preset_id, data, path)


def merge(base, extra):
    result = dict(base)
    for key, value in extra.items():
        both = isinstance(value, dict) and isinstance(result.get(key), dict)
        result[key] = merge(result[key], value) if both else value
    return result


def validate_settings(data, where, complete=False):
    """Validate one settings layer, or the merged result when `complete`."""
    top = ("schema", "theme", "fonts", "icons", "cursor", "roles", "adapters")
    check_keys(where, data, top, ("theme", "fonts", "icons", "cursor") if complete else ())
    if "schema" in data:
        check_schema(where, data)
    theme = data.get("theme", {})
    if isinstance(theme, dict) and "variant" in theme:
        raise ConfigError(f"{where}: theme.variant: remove it; dark or light is part of the theme itself")
    check_keys(f"{where}: theme", theme, ("name",), ("name",) if complete else ())
    if "name" in theme and not valid_ref(theme["name"]):
        raise ConfigError(f"{where}: theme.name: invalid name {theme['name']!r}")
    fonts = data.get("fonts", {})
    check_keys(f"{where}: fonts", fonts, FONT_KEYS, FONT_KEYS[:3] if complete else ())
    for key, value in fonts.items():
        if key.endswith("family"):
            check_text(f"{where}: fonts.{key}", value, extra=",:")
        else:
            check_size(f"{where}: fonts.{key}", value, 4, 72)
    for label, keys, needed in (("icons", ("theme", "light_theme"), ("theme",)),
                                ("cursor", ("theme", "size"), ("theme", "size"))):
        table = data.get(label, {})
        check_keys(f"{where}: {label}", table, keys, needed if complete else ())
        for key in ("theme", "light_theme"):
            if key in table:
                check_text(f"{where}: {label}.{key}", table[key], extra="/")
    if "size" in data.get("cursor", {}):
        check_size(f"{where}: cursor.size", data["cursor"]["size"], 8, 256)
    check_roles(f"{where}: roles", data.get("roles", {}))
    adapters = data.get("adapters", {})
    if not isinstance(adapters, dict):
        raise ConfigError(f"{where}: adapters: expected a table")
    for name, table in adapters.items():
        check_keys(f"{where}: adapters.{name}", table, ("enabled", "options"))
        if not isinstance(table.get("enabled", True), bool):
            raise ConfigError(f"{where}: adapters.{name}.enabled: expected true or false")
        if not isinstance(table.get("options", {}), dict):
            raise ConfigError(f"{where}: adapters.{name}.options: expected a table")
    return data


def valid_ref(value):
    """A theme name, or the absolute path of a theme file."""
    return isinstance(value, str) and bool(
        NAME.fullmatch(value) or value.startswith("/") and value.endswith((".toml", ".conf"))
        and not UNSAFE.search(value))


def load_defaults(paths):
    return validate_settings(read_toml(paths.source / "settings.toml"), "settings.toml", True)


def load_user_settings(paths, changes=()):
    """This machine's config.toml, with (table, key, value) changes not yet written."""
    data = {}
    if paths.user_config.exists():
        data = validate_settings(read_toml(paths.user_config), paths.user_config)
    for table, key, value in changes:
        data = merge(data, {table: {key: value}})
    return validate_settings(data, "new settings" if changes else paths.user_config)


def load_settings(paths, changes=()):
    """Defaults, then config.toml."""
    merged = merge(load_defaults(paths), load_user_settings(paths, changes))
    return validate_settings(merged, "merged settings", True)


def initial_config(defaults):
    """The first config.toml, written when a theme is applied without one."""
    fonts, icons, cursor = defaults["fonts"], defaults["icons"], defaults["cursor"]
    return f"""# Appearance of the whole desktop. After editing this file, run: sys-theme apply
# `sys-theme set` and `sys-theme apply NAME` change values here and apply them.

[theme]
name = {json.dumps(defaults["theme"]["name"])} # see: sys-theme list

[fonts]
family = {json.dumps(fonts["family"], ensure_ascii=False)}
ui_size = {fonts["ui_size"]}
monospace_size = {fonts["monospace_size"]}

[icons]
theme = {json.dumps(icons["theme"])}
light_theme = {json.dumps(icons.get("light_theme", icons["theme"]))} # used by light themes

[cursor]
theme = {json.dumps(cursor["theme"])}
size = {cursor["size"]}
"""


def resolve_roles(palette, variant, chosen):
    """Every role as a colour: chosen values first, the rest derived from them."""
    chosen = {**DEFAULT_ROLES, **chosen}
    roles = {role: palette.get(value, value) for role, value in chosen.items()}
    for role, value in DERIVED_ROLES[variant].items():
        if role not in roles:
            first, other, weight = value if isinstance(value, tuple) else (value, value, 0)
            roles[role] = color.mix(roles[first], roles.get(other, other), weight)
            if role in SURFACE_STEPS[variant]:
                roles[role] = color.step(roles[role], roles["background"], roles["foreground"],
                                         *SURFACE_STEPS[variant][role])
    return roles


def resolve(preset, settings):
    """The values templates may use. Everything here is plain data."""
    fonts, icons = settings["fonts"], settings["icons"]
    light = preset.variant == "light"

    def font(prefix, size):
        return {"family": fonts.get(f"{prefix}_family", fonts["family"]), "size": size}

    return {
        "theme": {"id": preset.id, "name": preset.name, "variant": preset.variant},
        "palette": dict(preset.palette),
        "role": resolve_roles(preset.palette, preset.variant,
                              {**preset.roles, **settings.get("roles", {})}),
        "fonts": {"ui": font("ui", fonts["ui_size"]),
                  "document": font("document", fonts.get("document_size", fonts["ui_size"])),
                  "mono": font("monospace", fonts["monospace_size"])},
        "icons": {"name": icons.get("light_theme", icons["theme"]) if light else icons["theme"]},
        "cursor": {"name": settings["cursor"]["theme"], "size": settings["cursor"]["size"]},
        "apps": dict(preset.apps),
    }


def contrast_warnings(context, minimum=4.5):
    role = context["role"]
    return [f"low contrast {color.contrast(role[a], role[b]):.1f}:1 for {a} on {b} (want {minimum}:1)"
            for a, b in CONTRAST_PAIRS if color.contrast(role[a], role[b]) < minimum]


def dump_toml(data):
    """Write settings and palettes. JSON strings, numbers and lists are valid TOML."""
    lines = []

    def walk(prefix, table):
        flat = {k: v for k, v in table.items() if not isinstance(v, dict)}
        if flat and prefix:
            lines.extend(["", f"[{prefix}]"])
        lines.extend(f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in flat.items())
        for key, value in table.items():
            if isinstance(value, dict):
                walk(f"{prefix}.{key}" if prefix else key, value)

    walk("", data)
    return "\n".join(lines) + "\n"
