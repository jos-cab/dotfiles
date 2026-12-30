"""Edit single keys of an INI file, leaving every other byte alone.

The section "" is what comes before the first header, or a whole file without any.
"""


def _bounds(lines, section):
    if not section:
        return -1, next((i for i, line in enumerate(lines) if line.lstrip().startswith("[")), len(lines))
    header = f"[{section}]"
    for start, line in enumerate(lines):
        if line.strip() == header:
            end = start + 1
            while end < len(lines) and not lines[end].lstrip().startswith("["):
                end += 1
            return start, end
    return None


def _find(lines, section, key):
    """Line of the key. If it is repeated, the last one, which is what apps use."""
    found, inside = None, not section
    for index, line in enumerate(lines):
        if line.lstrip().startswith("["):
            inside = bool(section) and line.strip() == f"[{section}]"
        elif inside:
            name, sep, _ = line.partition("=")
            if sep and name.strip() == key:
                found = index
    return found


def has_section(text, section):
    return _bounds(text.split("\n"), section) is not None


def get(text, section, key):
    lines = text.split("\n")
    index = _find(lines, section, key)
    return None if index is None else lines[index].partition("=")[2].strip()


def put(text, section, key, value):
    lines = text.split("\n")
    index = _find(lines, section, key)
    if index is not None:
        carriage = "\r" if lines[index].endswith("\r") else ""
        lines[index] = f"{lines[index].partition('=')[0]}={value}{carriage}"
        return "\n".join(lines)
    bounds = _bounds(lines, section)
    if bounds is None:
        at = len(lines) - 1 if lines[-1] == "" else len(lines)
        lines[at:at] = [f"[{section}]", f"{key}={value}"]
    else:
        lines.insert(bounds[0] + 1, f"{key}={value}")
    return "\n".join(lines)


def drop(text, section, key):
    lines = text.split("\n")
    index = _find(lines, section, key)
    if index is not None:
        del lines[index]
    return "\n".join(lines)


def drop_section_if_empty(text, section):
    lines = text.split("\n")
    bounds = _bounds(lines, section)
    if section and bounds and not any(line.strip() for line in lines[bounds[0] + 1:bounds[1]]):
        del lines[bounds[0]]
    return "\n".join(lines)
