"""Change single values of a TOML file, keeping comments and everything else.

Python can read TOML but not write it. Only the common layout is edited: one
`key = value` per line under a `[table]` header. The result is parsed again, and
anything this does not understand is refused instead of being damaged.
"""
import json
import re
import tomllib

from .errors import ConfigError

HEADER = re.compile(r"\s*\[([^\[\]]+)\]\s*(#.*)?")
# A one-line string, number or boolean, then an optional comment.
VALUE = re.compile(r"""(\s*)("(?:[^"\\]|\\.)*"|'[^']*'|[^\s#"'\[{]+)(\s*(?:#.*)?)""")


def get(text, table, key):
    value = tomllib.loads(text)
    for part in (*table.split("."), key):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def _locate(lines, table, key):
    """(header line, line of the key), each None if absent."""
    header = found = None
    inside = False
    for index, line in enumerate(lines):
        match = HEADER.fullmatch(line.rstrip("\r"))
        if match:
            inside = ".".join(p.strip().strip("\"'") for p in match[1].split(".")) == table
            header = index if inside else header
        elif inside and line.partition("=")[0].strip() == key and "=" in line:
            found = index
    return header, found


def _checked(text, table, key, value):
    """The new text, if it differs from the old one in this value only."""
    before, after = text
    expected = tomllib.loads(before)
    parent = expected
    for part in table.split("."):
        parent = parent.setdefault(part, {})
    if value is None:
        parent.pop(key, None)
    else:
        parent[key] = value

    def without_empty(data):
        return {k: v for k, v in ((k, without_empty(v) if isinstance(v, dict) else v)
                                  for k, v in data.items()) if v != {}}
    try:
        if without_empty(tomllib.loads(after)) == without_empty(expected):
            return after
    except tomllib.TOMLDecodeError:
        pass
    raise ConfigError(f"cannot change {table}.{key} without damaging the file; edit it by hand")


def put(text, table, key, value):
    lines = text.split("\n")
    written = json.dumps(value, ensure_ascii=False)  # valid TOML for text, numbers and booleans
    header, index = _locate(lines, table, key)
    if index is not None:
        left, _, right = lines[index].partition("=")
        match = VALUE.fullmatch(right)
        if not match:
            raise ConfigError(f"cannot change {table}.{key} without damaging the file; edit it by hand")
        lines[index] = f"{left}={match[1]}{written}{match[3]}"
    elif header is not None:
        end = header + 1
        while end < len(lines) and not lines[end].lstrip().startswith("["):
            end += 1
        while end > header + 1 and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
            end -= 1  # before blank lines and a comment that introduces the next table
        lines.insert(end, f"{key} = {written}")
    else:
        body = text.rstrip("\n")
        lines = [*([body, ""] if body else []), f"[{table}]", f"{key} = {written}", ""]
    return _checked((text, "\n".join(lines)), table, key, value)


def drop(text, table, key):
    lines = text.split("\n")
    header, index = _locate(lines, table, key)
    if index is None:
        return text
    del lines[index]
    rest = header + 1
    while rest < len(lines) and not lines[rest].strip():
        rest += 1
    if rest == len(lines) or lines[rest].lstrip().startswith("["):  # nothing left in this table
        start = header - 1 if header and not lines[header - 1].strip() else header
        del lines[start:header + 1]
    return _checked((text, "\n".join(lines)), table, key, None)
