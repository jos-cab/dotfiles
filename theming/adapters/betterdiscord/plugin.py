"""Discord makes every colour of its interface from ramps of a hundred steps.

`--neutral-1` is the text of its dark mode and `--neutral-100` is black; its light mode
reads the same ramps from the other end. Replacing the ramps recolours all of Discord,
also the screens nobody thought of. Doing it once for each mode makes a preset look the
same in both, so the appearance chosen in Discord does not have to change.
"""
from adapters.app_design import FILTERS as SHARED
from adapters.app_design import css_hsl
from engine.color import mix

# Position on the ramp: plane or text. Between two of them the colours are blended.
NEUTRAL = {
    "dark": {1: "strong", 5: "text", 20: "dim", 33: "faint", 58: "float", 70: "raised", 80: "main", 86: "side",
             94: "desk", 100: "shadow"},
    "light": {1: "float", 3: "main", 5: "side", 8: "desk", 38: "faint", 47: "dim", 72: "text", 80: "strong",
              100: "strong"},
}
HUES = {"blurple": "accent", "red-new": "red", "green-new": "green", "yellow-new": "yellow", "orange-new": "yellow",
        "blue-new": "blue", "teal-new": "green", "pink": "accent"}


def _between(stops, position):
    below = max(p for p in stops if p <= position)
    above = min(p for p in stops if p >= position)
    return stops[below] if above == below else mix(stops[below], stops[above], (position - below) / (above - below))


def _line(name, value):
    hue, saturation, light = css_hsl(value)
    # Discord's own "saturation" accessibility setting keeps working.
    return f"\t--{name}-hsl: {hue:.1f} calc(var(--saturation-factor, 1) * {saturation:.1f}%) {light:.1f}%;"


def ramps(design, mode):
    """The declarations of every ramp, for Discord's `dark` or `light` mode."""
    front, back = ("strong", "desk") if mode == "dark" else ("main", "strong")
    ramp = {"neutral": {at: design[name] for at, name in NEUTRAL[mode].items()}}
    for name, source in HUES.items():
        ramp[name] = {1: mix(design[source], design[front], 0.88), 50: design[source],
                      100: mix(design[source], design[back], 0.92)}
    lines = [_line(f"{name}-{at}", _between(stops, at)) for name, stops in ramp.items() for at in range(1, 101)]
    # Translucent layers: a plain colour here, and the opacity where they are used.
    for at in (1, *range(4, 97, 4)):
        lines.append(_line(f"opacity-{at}", design["text"]))
        lines += [_line(f"opacity-{hue}-{at}", design[source]) for hue, source in
                  (("blurple", "accent"), ("red", "red"), ("green", "green"), ("yellow", "yellow"),
                   ("orange", "yellow"), ("blue", "blue"), ("teal", "green"), ("pink", "accent"))]
    return "\n".join(lines)


FILTERS = {**SHARED, "discord_ramps": ramps}
