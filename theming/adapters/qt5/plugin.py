"""Qt5 stores a font as 10 comma-separated fields with weight 50 for normal."""
from adapters.qt_common import palette


def qt_font(font):
    return f'"{font["family"]},{font["size"]},-1,5,50,0,0,0,0,0"'


def qt_palette(role, variant):
    return palette(role, variant, 21)


FILTERS = {"qt_font": qt_font, "qt_palette": qt_palette}
