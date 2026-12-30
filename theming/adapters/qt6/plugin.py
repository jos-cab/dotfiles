"""Qt6 stores a font as 16 comma-separated fields with weight 400 for normal.

The last two are stretch (0: unset) and style strategy (1: default). A 1 in
the stretch position squeezes text to 1% of its width.
"""
from adapters.qt_common import palette


def qt_font(font):
    return f'"{font["family"]},{font["size"]},-1,5,400,0,0,0,0,0,0,0,0,0,0,1"'


def qt_palette(role, variant):
    return palette(role, variant, 22)


FILTERS = {"qt_font": qt_font, "qt_palette": qt_palette}
