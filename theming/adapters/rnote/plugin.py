"""Rnote stores colours with channels from 0 to 1, as JSON objects or GVariant tuples."""
import json

from engine.color import channels


def _parts(value):
    return [round(part / 255, 3) for part in channels(value)]


def floats(value):
    red, green, blue = _parts(value)
    return json.dumps({"r": red, "g": green, "b": blue, "a": 1.0})


def numbers(value):
    return f"({', '.join(map(str, _parts(value)))}, 1.0)"


FILTERS = {"floats": floats, "numbers": numbers}
