"""Build a palette from an image, using Matugen's Material colours.

Matugen only extracts colours. The result is saved as an ordinary preset, so
applying it later does not depend on Matugen or its version.
"""
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .color import HEX, mix, readable
from .config import CONTRAST_PAIRS, DEFAULT_ROLES, PALETTE_KEYS, Preset, resolve_roles
from .errors import ConfigError, DependencyError, ThemeError

COMMON = {
    "text": "on_surface", "subtext1": "on_surface_variant", "overlay0": "outline",
    "mauve": "primary", "lavender": "secondary", "pink": "tertiary", "red": "error",
}
MATERIAL = {
    # Tones rise in this order, matching crust..surface2 of dark presets.
    "dark": {
        **COMMON, "crust": "surface_container_lowest", "mantle": "surface",
        "base": "surface_container_low", "surface0": "surface_container_high",
        "surface1": "surface_container_highest", "surface2": "surface_bright",
        "rosewater": "primary_fixed", "flamingo": "tertiary_fixed_dim",
    },
    # The window is the lightest tone and the rest gets darker, as in light presets.
    "light": {
        **COMMON, "base": "surface", "mantle": "surface_container", "crust": "surface_container_high",
        "surface0": "surface_container_highest", "surface1": "surface_dim",
        "surface2": "outline_variant", "rosewater": "primary", "flamingo": "tertiary",
    },
}
# Material has no green, yellow or blue. These fixed hues are tinted towards the
# primary colour so that success still looks green and a warning still yellow.
HUES = {
    "dark": {
        "peach": "#fab387", "yellow": "#f9e2af", "green": "#a6e3a1", "teal": "#94e2d5",
        "sky": "#89dceb", "sapphire": "#74c7ec", "blue": "#89b4fa",
    },
    "light": {
        "peach": "#c4500c", "yellow": "#9a6414", "green": "#2f7d20", "teal": "#137a80",
        "sky": "#0379a8", "sapphire": "#17768a", "blue": "#1e66f5",
    },
}
TINT = 0.15


def material_colors(document, variant):
    """Read `colors.<name>.<variant>.color` from Matugen 4 JSON output."""
    try:
        colors = {name: entry[variant]["color"].lower()
                  for name, entry in document["colors"].items()}
    except (KeyError, TypeError, AttributeError):
        raise ConfigError("unexpected Matugen output; version 4 is required") from None
    wanted = MATERIAL[variant].values()
    missing = sorted(set(wanted) - set(colors))
    if missing:
        raise ConfigError(f"Matugen output lacks: {', '.join(missing)}")
    invalid = [name for name in wanted if not HEX.fullmatch(colors[name])]
    if invalid:
        raise ConfigError(f"Matugen returned invalid colours for: {', '.join(invalid)}")
    return colors


def to_palette(colors, variant):
    palette = {key: colors[name] for key, name in MATERIAL[variant].items()}
    palette["subtext0"] = mix(palette["subtext1"], palette["overlay0"], 0.4)
    palette["maroon"] = mix(palette["red"], palette["pink"], 0.3)
    palette.update({key: mix(value, palette["mauve"], TINT) for key, value in HUES[variant].items()})
    return {key: palette[key] for key in PALETTE_KEYS}


def run_matugen(image, scheme, variant):
    if not shutil.which("matugen"):
        raise DependencyError("matugen is not installed (Arch package: matugen)")
    command = ["matugen", "image", str(image), "--dry-run", "--json", "hex", "--mode", variant,
               "--type", scheme, "--source-color-index", "0"]
    with tempfile.TemporaryDirectory() as home:  # ignore the user's own Matugen config
        env = {**os.environ, "HOME": home, "XDG_CONFIG_HOME": home, "XDG_CACHE_HOME": home}
        try:
            result = subprocess.run(command, env=env, stdin=subprocess.DEVNULL,
                                    capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ThemeError(f"matugen: {error}") from None
    if result.returncode:
        raise ThemeError(f"matugen failed: {result.stderr.strip()}")
    try:
        return json.loads(result.stdout)
    except ValueError:
        raise ThemeError("matugen did not return JSON") from None


def readable_roles(palette, variant):
    """Roles that need another lightness for the contrast every template relies on."""
    base = {role: palette[key] for role, key in DEFAULT_ROLES.items()}
    changed = {}
    for _ in range(3):  # derived surfaces move with the roles they come from
        for text, back in CONTRAST_PAIRS:
            roles = resolve_roles(palette, variant, changed)
            if text.startswith("on_"):
                text, back = back, text  # move the fill, not the text on it
            better = readable(roles[text], roles[back])
            if better != roles[text]:
                changed[text] = better
    return {role: value for role, value in changed.items() if value != base[role]}


def generate(image, preset_id, scheme="scheme-tonal-spot", extract=run_matugen, variant="dark"):
    """Returns preset data ready to be written as TOML."""
    image = Path(image)
    if not image.is_file():
        raise ConfigError(f"image not found: {image}")
    palette = to_palette(material_colors(extract(image, scheme, variant), variant), variant)
    data = {
        "schema": 1, "name": preset_id, "variant": variant, "palette": palette,
        "source": {"kind": "matugen", "scheme": scheme,
                   "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest()},
    }
    if roles := readable_roles(palette, variant):
        data["roles"] = roles
    Preset.parse(preset_id, data, "generated palette")
    return data
