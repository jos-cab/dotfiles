"""What the qt5 and qt6 adapters share: a QPalette for the Fusion style.

Fusion does not paint `Button` as given. It brightens dark colours by up to 30%,
drops a quarter of the saturation, and also uses the result, 4% lighter, behind
tab pages. `fusion_button` finds the value that ends up as the colour we want.
"""
import colorsys

from engine.color import argb, channels, mix

ORDER = ("WindowText", "Button", "Light", "Midlight", "Dark", "Mid", "Text", "BrightText", "ButtonText",
         "Base", "Window", "Shadow", "Highlight", "HighlightedText", "Link", "LinkVisited",
         "AlternateBase", "NoRole", "ToolTipBase", "ToolTipText", "PlaceholderText", "Accent")


def _hex(parts):
    return "#" + "".join(f"{round(min(1, part) * 255):02x}" for part in parts)


def _painted(value):
    """QFusionStylePrivate::buttonColor"""
    red, green, blue = channels(value)
    gray = (red * 11 + green * 16 + blue * 5) // 32
    hue, saturation, bright = colorsys.rgb_to_hsv(red / 255, green / 255, blue / 255)
    bright = min(1, bright * (100 + max(1, int((180 - gray) / 6))) / 100)
    return colorsys.hsv_to_rgb(hue, saturation * 0.75, bright)


def fusion_button(wanted):
    red, green, blue = (part / 255 for part in channels(wanted))
    hue, saturation, bright = colorsys.rgb_to_hsv(red, green, blue)
    saturation = min(1, saturation / 0.75)
    candidates = [_hex(colorsys.hsv_to_rgb(hue, saturation, bright * step / 200)) for step in range(120, 201)]
    return min(candidates, key=lambda c: abs(max(_painted(c)) - bright))


def palette(role, variant, count):
    """The three groups of a qt5ct or qt6ct colour scheme, by name instead of by position."""
    dark = variant == "dark"
    # Fusion paints tab pages in the colour of buttons: `control` would make the page the
    # lightest surface of the window and hide the buttons on it.
    button = role["chrome"] if dark else role["view"]
    active = {
        "Window": role["background"], "WindowText": role["foreground"],
        "Base": role["view"], "AlternateBase": role["view_alt"], "Text": role["foreground"],
        "PlaceholderText": role["foreground_dim"],
        "Button": fusion_button(button), "ButtonText": role["foreground"], "BrightText": role["error"],
        # Bevels and separators. Light must be the lightest and Shadow the darkest in both variants.
        "Light": mix(button, role["foreground"], 0.12) if dark else "#ffffff",
        "Midlight": mix(button, role["foreground"], 0.06) if dark else mix(button, role["background_deep"], 0.4),
        "Mid": mix(role["background"], "#000000", 0.15), "Dark": mix(role["background"], "#000000", 0.3),
        "Shadow": mix(role["background"], "#000000", 0.6),
        "Highlight": role["accent"], "HighlightedText": role["on_accent"], "Accent": role["accent"],
        "Link": role["link"], "LinkVisited": role["accent"], "NoRole": role["background"],
        "ToolTipBase": role["raised"], "ToolTipText": role["foreground"],
    }
    inactive = {**active, "Highlight": role["selection"], "HighlightedText": role["foreground"]}
    off = role["disabled"]
    disabled = {
        **active, "WindowText": off, "Text": off, "ButtonText": off, "BrightText": off, "Link": off,
        "LinkVisited": off, "PlaceholderText": off, "Base": role["background"],
        "AlternateBase": role["background"], "Button": fusion_button(role["background"]),
        "Highlight": role["line"], "HighlightedText": off, "Accent": role["line"],
    }
    return "\n".join(f"{name}_colors=" + ", ".join(argb(group[key]) for key in ORDER[:count])
                     for name, group in (("active", active), ("inactive", inactive), ("disabled", disabled)))
