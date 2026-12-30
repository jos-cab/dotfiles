"""Which module edits a file that belongs to an application, chosen by its suffix.

All offer has_section, get, put, drop and drop_section_if_empty on text, so a
journal entry [file, section, key, old, new] can be undone without knowing more.
"""
from . import cssedit, ini, jsonedit


def editor(file):
    return {".json": jsonedit, ".css": cssedit}.get("." + str(file).rpartition(".")[2], ini)


def edits_of(kind, item):
    """(section, key, value template) for each change an adapter table asks for."""
    if kind == "ini":
        return [(section, key, value) for section, keys in item["set"].items() for key, value in keys.items()]
    if kind == "json":
        return [("", key, value) for key, value in item["set"].items()]
    return [("", item["name"], cssedit.PRESENT)]
