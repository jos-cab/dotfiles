"""Add or remove one `@import` of a CSS file, leaving every other byte alone.

The interface is that of ini.py: the key is the imported file, the value is
always PRESENT and the section is unused.
"""
import re

PRESENT = "imported"


def _line(text, name):
    blank = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m[0]), text, flags=re.S)
    return re.search(rf"""^[ \t]*@import\s+(?:url\(\s*)?["']{re.escape(name)}["']\s*\)?\s*;[ \t]*\n?""", blank, re.M)


def has_section(text, section):
    return True


def get(text, section, key):
    return PRESENT if _line(text, key) else None


def put(text, section, key, value):
    if _line(text, key):
        return text
    # Imports only count before the first rule; only @charset may come earlier.
    at = re.match(r'(?:@charset "[^"]*";\n?)?', text).end()
    return f'{text[:at]}@import url("{key}");\n{text[at:]}'


def drop(text, section, key):
    found = _line(text, key)
    return text[:found.start()] + text[found.end():] if found else text


def drop_section_if_empty(text, section):
    return text
