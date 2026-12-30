"""Colour helpers, also available to every template as filters."""
import colorsys
import re

HEX = re.compile(r"#[0-9a-f]{6}")


def channels(value):
    if not isinstance(value, str) or not HEX.fullmatch(value):
        raise ValueError(f"not a #rrggbb colour: {value!r}")
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def bare(value):
    """#rrggbb -> rrggbb"""
    channels(value)
    return value[1:]


def rgb(value):
    """#rrggbb -> 'r, g, b'"""
    return ", ".join(map(str, channels(value)))


def argb(value, alpha="ff"):
    """#rrggbb -> #aarrggbb"""
    return f"#{alpha}{bare(value)}"


def mix(value, other, weight):
    """Blend `weight` (0..1) of `other` into `value`."""
    pairs = zip(channels(value), channels(other))
    return "#" + "".join(f"{round(a * (1 - weight) + b * weight):02x}" for a, b in pairs)


def _linear(value):
    parts = [c / 255 for c in channels(value)]
    return [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts]


def contrast(first, second):
    """WCAG contrast ratio."""
    def luminance(value):
        parts = _linear(value)
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    low, high = sorted((luminance(first), luminance(second)))
    return (high + 0.05) / (low + 0.05)


def lab(value):
    """CIE L*a*b*, where equal distances look about equally different."""
    red, green, blue = _linear(value)
    white = (0.9505, 1.0, 1.089)
    x, y, z = ((0.4124 * red + 0.3576 * green + 0.1805 * blue) / white[0],
               (0.2126 * red + 0.7152 * green + 0.0722 * blue) / white[1],
               (0.0193 * red + 0.1192 * green + 0.9505 * blue) / white[2])
    x, y, z = (t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116 for t in (x, y, z))
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def lightness(value):
    """L*, 0 to 100. WCAG contrast is for text; this is for telling two surfaces apart."""
    return lab(value)[0]


def difference(first, second):
    """How different two colours look (CIE76): about 2 is just noticeable side by side."""
    return sum((a - b) ** 2 for a, b in zip(lab(first), lab(second))) ** 0.5


def step(value, background, foreground, low, high):
    """Keep `value` if it is `low` to `high` L* from the background, else blend it until it is.

    Negative steps are darker. The blend is with colours of the theme, so its tint stays.
    """
    start = lightness(value) - lightness(background)
    if low <= start <= high:
        return value
    if start < low:
        goal, end = low, foreground if lightness(foreground) > lightness(background) else "#ffffff"
    else:
        goal, end = high, foreground if lightness(foreground) < lightness(background) else "#000000"
    if abs(start) > abs(goal) and start * goal > 0:
        end = background  # the right direction, but too far
    steps = [mix(value, end, weight / 200) for weight in range(201)]
    return min(steps, key=lambda c: abs(lightness(c) - lightness(background) - goal))


def readable(value, background, minimum=4.5):
    """Keep hue and saturation, moving lightness only until text is readable."""
    if contrast(value, background) >= minimum:
        return value
    hue, light, saturation = colorsys.rgb_to_hls(*(c / 255 for c in channels(value)))
    end = 1 if contrast("#ffffff", background) > contrast("#000000", background) else 0
    for step in range(1, 256):
        parts = colorsys.hls_to_rgb(hue, light + (end - light) * step / 255, saturation)
        value = "#" + "".join(f"{round(part * 255):02x}" for part in parts)
        if contrast(value, background) >= minimum:
            break
    return value


FILTERS = {"bare": bare, "rgb": rgb, "argb": argb, "mix": mix, "readable": readable}
