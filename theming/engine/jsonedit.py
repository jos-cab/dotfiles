"""Edit single top-level values of a JSON file, leaving every other byte alone.

Comments and trailing commas are accepted, as in VS Code's settings. Values are
JSON source text. The `section` argument exists to match ini.py; it is unused.
"""
import ast
import json
import re

from .errors import ConfigError

_TOKEN = re.compile(r'"(?:[^"\\\n]|\\.)*"|//[^\n]*|/\*.*?\*/|[{}\[\],:]|[^\s{}\[\],:"/]+|\s+|.', re.S)


def _tokens(text):
    return [(m.start(), m.end(), m[0]) for m in _TOKEN.finditer(text)
            if not m[0].isspace() and not m[0].startswith(("//", "/*"))]


def _entries(text):
    """[(key, key start, value start, value end)] of the outermost object."""
    tokens, found, index = _tokens(text), [], 1
    if not tokens or tokens[0][2] != "{":
        raise ConfigError("expected a JSON object")
    while index < len(tokens) and tokens[index][2] != "}":
        if index + 2 >= len(tokens) or tokens[index][2][0] != '"' or tokens[index + 1][2] != ":":
            raise ConfigError("not valid JSON")
        key, first, depth = index, index + 2, 0
        index = first
        while index < len(tokens) and (depth or tokens[index][2] not in ",}"):
            depth += {"{": 1, "[": 1, "}": -1, "]": -1}.get(tokens[index][2], 0)
            index += 1
        if index == first or index >= len(tokens):
            raise ConfigError("not valid JSON")
        found.append((json.loads(tokens[key][2]), tokens[key][0], tokens[first][0], tokens[index - 1][1]))
        index += tokens[index][2] == ","
    if index != len(tokens) - 1:
        raise ConfigError("not valid JSON")
    return found


def _find(text, key):
    """The last entry with this key, which is what readers use."""
    return next((entry for entry in reversed(_entries(text)) if entry[0] == key), None)


def has_section(text, section):
    return bool(text.strip())


def get(text, section, key):
    if not text.strip():
        return None
    entry = _find(text, key)
    return entry and text[entry[2]:entry[3]]


def put(text, section, key, value):
    text = text if text.strip() else "{}\n"
    entry = _find(text, key)
    if entry:
        return text[:entry[2]] + value + text[entry[3]:]
    at = _tokens(text)[0][1]
    entries = _entries(text)
    indent = re.search(r"[ \t]*$", text[:entries[0][1]])[0] if entries else "    "
    if entries and "\n" not in text[at:entries[0][1]]:  # everything on one line
        return f"{text[:at]}{json.dumps(key)}: {value}, {text[at:]}"
    at += len(re.match(r"(?:[ \t]*//[^\n]*)?", text[at:])[0])  # stay behind a note on that line
    end = "," if entries else "" if text[at:at + 1] == "\n" else "\n"
    return f"{text[:at]}\n{indent}{json.dumps(key)}: {value}{end}{text[at:]}"


def drop(text, section, key):
    entry = _find(text, key) if text.strip() else None
    if not entry:
        return text
    _, start, _, end = entry
    tokens = _tokens(text)
    before = next(token for token in reversed(tokens) if token[1] <= start)
    after = next(token for token in tokens if token[0] >= end)
    if after[2] == ",":
        end = after[1]
    head, tail = text[:start], text[end:]
    if after[2] != "," and before[2] == ",":  # it was the last one
        head = head[:before[0]] + head[before[1]:]
    if re.search(r"\n[ \t]*$", head) and re.match(r"[ \t]*\n", tail):
        return re.sub(r"\n[ \t]*$", "", head) + tail
    return head + tail.lstrip(" \t") if after[2] == "," else head.rstrip(" \t") + tail


def drop_section_if_empty(text, section):
    return "" if re.fullmatch(r"\s*\{\s*\}\s*", text) else text


# Values as gsettings prints them, and JSON objects that applications keep in them.

def alike(first, second):
    """Equal, but for the digits lost by programs that keep 0.847 in single precision."""
    if isinstance(first, dict) and isinstance(second, dict):
        return first.keys() == second.keys() and all(alike(first[key], second[key]) for key in first)
    if isinstance(first, (list, tuple)) and isinstance(second, (list, tuple)):
        return len(first) == len(second) and all(map(alike, first, second))
    if type(first) in (int, float) and type(second) in (int, float):
        return abs(first - second) < 1e-6
    return first == second


def same_value(first, second):
    """gsettings prints 0.597 as 0.59699999999999998, so texts cannot be compared."""
    try:
        return alike(ast.literal_eval(first), ast.literal_eval(second))
    except (SyntaxError, ValueError):
        return first == second


def stored_json(text):
    """The object in a GVariant string, {} if the string is empty."""
    return json.loads(ast.literal_eval(text) or "{}")


def json_text(value):
    return f"'{json.dumps(value, separators=(',', ':'))}'"


def revert(now, old, new):
    """`now` with every part we changed from `old` to `new` put back, unless it changed since."""
    if alike(now, new):
        return old
    if not all(isinstance(value, dict) for value in (now, old, new)):
        return now
    result = {}
    for key, value in now.items():
        if key not in new:
            result[key] = value
        elif key in old or isinstance(value, dict) and any(isinstance(part, dict) for part in value.values()):
            result[key] = revert(value, old.get(key, {}), new[key])
        elif not alike(value, new[key]):  # else we added it: without it, the application uses its own value
            result[key] = value
    return result
