"""What the Discord and Spotify adapters share: one set of planes, texts and signals.

Both applications draw their own interface, so they need more colours than a toolkit
does, and distances between them that suit large areas instead of small widgets:

    desk    the window, seen between panels
    side    navigation: channels, library
    main    what is being read; the background of the theme
    raised  cards, fields and tiles on `main`
    float   menus, dialogs and tooltips, above everything

The accent is for the main action and for what is on. Hover and selection are neutral,
so that they never compete with a message or with the cover of an album.
"""
from engine.color import channels, contrast, lab, lightness, mix, readable, rgb, step

# Below these a signal is a grey, and is missed in the corner of an eye. Red needs most:
# it is the colour of unread mentions.
SIGNAL_CHROMA = {"red": 34, "green": 20, "yellow": 24, "blue": 16}
ACCENT_CHROMA = 17


def _from_lab(light, a, b):
    y = (light + 16) / 116
    x, y, z = (t ** 3 if t > 6 / 29 else (t - 16 / 116) / 7.787 for t in (y + a / 500, y, y - b / 200))
    x, z = x * 0.9505, z * 1.089
    linear = (3.2406 * x - 1.5372 * y - 0.4986 * z, -0.9689 * x + 1.8758 * y + 0.0415 * z,
              0.0557 * x - 0.2040 * y + 1.0570 * z)
    parts = [12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in (max(0, c) for c in linear)]
    return "#" + "".join(f"{round(min(1, part) * 255):02x}" for part in parts)


def chroma(value):
    _, a, b = lab(value)
    return (a * a + b * b) ** 0.5


def vivid(value, least):
    """The same hue and lightness with at least this much chroma."""
    light, a, b = lab(value)
    now = chroma(value)
    return value if now >= least or now < 1 else _from_lab(light, a * least / now, b * least / now)


def tier(value, back, target):
    """Fade text into its background until it has about this contrast, never below 4.5."""
    value = readable(value, back, max(4.5, target))
    for weight in range(1, 90):
        faded = mix(value, back, weight / 100)
        if contrast(faded, back) < target:
            break
        last = faded
    else:
        return value
    return last if weight > 1 else value


def on(fill, *choices):
    """The text colour that reads best on a filled button or badge."""
    return max(choices, key=lambda c: contrast(c, fill))


def design(role, variant):
    dark = variant == "dark"
    back, fore = role["background"], role["foreground"]
    extreme = "#ffffff" if dark else "#000000"

    def level(value, low, high):
        return step(value, back, fore, low, high)

    if dark:
        # Near-black palettes have no room below: full steps would end in plain black.
        room = min(1, max(0.6, lightness(back) / 15))
        planes = {
            "desk": level(role["background_deep"], -7.5 * room, -5.5 * room),
            "side": level(role["background_alt"], -3.8 * room, -2.6 * room),
            "main": back,
            "raised": level(role["chrome"], 4.5, 6), "float": level(role["raised"], 8.5, 10.5),
        }
    else:
        # Light themes read the other way round: content is lightest, tiles are a shade darker.
        planes = {
            "desk": level(role["background_deep"], -8, -6), "side": level(role["background_alt"], -2.4, -1.4),
            "main": role["view"], "raised": level(role["background_alt"], -2.4, -1.4), "float": "#ffffff",
        }
    # Text must be readable on the least favourable plane it appears on.
    worst = planes["float"] if dark else planes["side"]
    text = readable(fore, worst, 7)
    strong = mix(text, extreme, 0.35)
    full = contrast(text, worst)
    texts = {
        "strong": strong, "text": text,
        "dim": tier(role["foreground_dim"], worst, min(6.6, full * 0.78)),
        "faint": tier(role["foreground_dim"], worst, 4.6),
    }
    accent = readable(vivid(role["accent"], ACCENT_CHROMA), planes["main"], 5 if dark else 4.5)
    out = {**planes, **texts, "accent": accent, "accent_hover": mix(accent, extreme, 0.14),
           "accent_press": mix(accent, planes["main"], 0.18),
           "on_accent": on(accent, planes["desk"] if dark else "#ffffff", "#ffffff" if dark else strong),
           "accent_text": readable(accent, worst), "link": readable(vivid(role["link"], 14), worst),
           "shadow": mix(planes["desk"], "#000000", 0.75) if dark else mix(strong, planes["desk"], 0.3),
           "fore": rgb(text), "accent_rgb": rgb(accent), "main_rgb": rgb(planes["main"])}
    for name, source in (("red", "error"), ("green", "success"), ("yellow", "warning"), ("blue", "info")):
        value = vivid(role[source], SIGNAL_CHROMA[name])
        if name == "red" and dark and value != role[source]:
            # A pale, muted red turns into pink on a badge. Deepen it instead, for white text.
            _, a, b = lab(value)
            value = _from_lab(49, a * 1.25, b * 1.25)
        out[name] = value
        out[f"{name}_text"] = readable(value, worst)
        # Filled buttons and badges, with their text. Pale signals take dark text.
        out[f"on_{name}"] = on(value, planes["desk"] if dark else strong, "#ffffff")
        out[f"{name}_soft"] = mix(planes["main"], value, 0.16 if dark else 0.12)
        out[f"{name}_rgb"] = rgb(value)
    return out


def css_hsl(value):
    """The three parts of hsl(), as custom properties of applications want them."""
    red, green, blue = (c / 255 for c in channels(value))
    high, low = max(red, green, blue), min(red, green, blue)
    light, spread = (high + low) / 2, high - low
    if not spread:
        return 0, 0, light * 100
    hue = {red: (green - blue) / spread % 6, green: (blue - red) / spread + 2,
           blue: (red - green) / spread + 4}[high]
    return hue * 60, spread / (1 - abs(2 * light - 1)) * 100, light * 100


FILTERS = {"design": design}
