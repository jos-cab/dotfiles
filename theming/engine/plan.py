"""Turn adapters and resolved values into a complete list of changes.

Building a plan only reads. Every rendering, dependency and ownership error
surfaces here, before anything is written.
"""
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import tomledit
from .adapter import relative
from .config import initial_config
from .editors import edits_of, editor
from .errors import ConfigError
from .fsutil import read_text
from .jsonedit import alike, json_text, same_value, stored_json
from .paths import REPO_DIR
from .store import MANIFEST, generation_id


@dataclass
class Plan:
    theme: dict
    files: dict
    generation: str = ""
    links: list = field(default_factory=list)      # [path, old target or None, new target]
    ini: list = field(default_factory=list)        # [file, section, key, old or None, new], see editors.py
    gsettings: list = field(default_factory=list)  # [schema, key, old, new]
    wanted: list = field(default_factory=list)     # [schema, key, value] of those with `factory`
    reloads: list = field(default_factory=list)    # [command, ok codes, apply only, seconds]
    config: dict = field(default_factory=dict)     # see plan_config
    restart: list = field(default_factory=list)    # applications that need a restart
    skipped: list = field(default_factory=list)
    problems: list = field(default_factory=list)   # anything here blocks applying

    def is_noop(self, current):
        return (self.generation == current
                and all(old == new for _, old, new in self.links)
                and all(old == new for *_, old, new in self.ini)
                and all(old == new for *_, old, new in self.gsettings)
                and self.config.get("old") == self.config.get("new"))


def owned(paths, target):
    """Is this symlink target inside our state directory?"""
    return target is not None and target.startswith(f"{paths.state}{os.sep}")


def plan_config(paths, defaults, changes):
    """How config.toml changes: whole texts for writing, single values for undoing."""
    path = paths.user_config
    if _escapes(paths, path):
        raise ConfigError(f"{path} leads outside --home")
    old = read_text(path)
    text = initial_config(defaults) if old is None else old
    edits = []
    for table, key, value in changes:
        before = tomledit.get(text, table, key)
        if before != value:
            text = tomledit.put(text, table, key, value)
        edits.append([table, key, None if old is None else before, value])
    return {"path": str(path), "old": old, "new": text, "edits": edits}


def adapter_options(adapter, settings):
    given = settings.get("adapters", {}).get(adapter.name, {}).get("options", {})
    unknown = sorted(set(given) - set(adapter.options))
    if unknown:
        raise ConfigError(f"adapter {adapter.name}: unknown options: {', '.join(unknown)}")
    for key, value in given.items():
        if type(value) is not type(adapter.options[key]):
            raise ConfigError(f"adapter {adapter.name}: option {key} has the wrong type")
    return {**adapter.options, **given}


def select_adapters(paths, adapters, settings, system):
    configured = settings.get("adapters", {})
    unknown = sorted(set(configured) - {a.name for a in adapters})
    if unknown:
        raise ConfigError(f"settings mention unknown adapters: {', '.join(unknown)}")
    active, skipped = [], []
    for adapter in adapters:
        if not configured.get(adapter.name, {}).get("enabled", adapter.enabled):
            skipped.append(f"{adapter.name}: disabled")
        elif adapter.detect and not _present(paths, system, adapter.detect):
            skipped.append(f"{adapter.name}: {adapter.detect} "
                           + ("does not exist" if adapter.detect.startswith("~/") else "is not installed"))
        else:
            active.append(adapter)
    return active, skipped


def _present(paths, system, detect):
    """A command, or a path the application creates, written as ~/..."""
    if detect.startswith("~/"):
        return (paths.home / relative("detect", detect[2:])).exists()
    return system.which(detect)


def _merged(where, old, value, factory=None, wanted=None):
    """The JSON object in a gsettings string, with the parts in `value` replaced.

    With `factory`, a part is only replaced while it has its value from there or from
    `wanted`, what the theme in use asked for. A part is a value or an object of plain values,
    such as one colour.
    """
    def merge(into, new, *known):
        result = dict(into)
        for key, item in new.items():
            now, before = into.get(key), [known_part.get(key) for known_part in known]
            if isinstance(item, dict) and isinstance(now, dict) and \
                    (factory is None or any(isinstance(part, dict) for part in item.values())):
                result[key] = merge(now, item, *[part if isinstance(part, dict) else {} for part in before])
            elif factory is None or any(part is not None and alike(now, part) for part in before):
                result[key] = item
        return result
    try:
        before, change = stored_json(old), json.loads(value)
        known = [json.loads(factory), json.loads(wanted or "{}")] if factory else []
        # Nothing stored yet means that the application still uses its factory values.
        after = change if factory and not before else merge(before, change, *known)
    except (AttributeError, SyntaxError, TypeError, ValueError):
        raise ConfigError(f"{where}: cannot merge into {old}") from None
    return old if after == before else json_text(after)


def _chosen(old, factory, wanted):
    """Is this value neither the factory one nor what the theme in use asked for?"""
    return not any(same_value(old, text) for text in (factory, wanted) if text is not None)


def _gvariant(where, value, kind):
    if kind == "int":
        try:
            return str(int(value))
        except ValueError:
            raise ConfigError(f"{where}: expected a whole number, got {value!r}") from None
    if kind == "numbers":
        if not re.fullmatch(r"\([-0-9., ]+\)", value):
            raise ConfigError(f"{where}: expected numbers in brackets, got {value!r}")
        return value
    if any(char in value for char in "'\\\n"):
        raise ConfigError(f"{where}: unsafe characters in {value!r}")
    return f"'{value}'"


def build(paths, adapters, settings, context, renderer, system, wanted=()):
    """`wanted` is that list of the theme in use, to tell its values from the user's."""
    active, skipped = select_adapters(paths, adapters, settings, system)
    plan = Plan(theme=context["theme"], files={}, skipped=skipped)
    prepared = []
    for adapter in active:
        values = {**context, "options": adapter_options(adapter, settings),
                  "paths": {"config": str(paths.config), "data": str(paths.data),
                            "current": str(paths.current / adapter.name),
                            "adapter": str(adapter.path)}}

        def text(source, where, adapter=adapter, values=values):
            return renderer.render(source, values, adapter.filters, f"{adapter.name}: {where}")

        prepared.append((adapter, text))
        for item in adapter.render:
            source = (adapter.path / item["template"]).read_text(encoding="utf-8")
            plan.files[f"{adapter.name}/{item['output']}"] = text(source, item["template"])
        for item in adapter.requires:
            if "path" in item:
                target = text(item["path"], "requires.path")
                present = Path(target).exists()
            else:
                target = item["command"]
                present = system.which(target)
            if not present:
                plan.problems.append(f"{adapter.name}: needs {target} (package {item['package']})")
    plan.files[MANIFEST] = json.dumps(
        {"schema": 1, "theme": context["theme"], "adapters": [a.name for a in active]},
        indent=2, sort_keys=True) + "\n"
    plan.generation = generation_id(plan.files)
    for adapter, text in prepared:
        _external(plan, paths, adapter, text, system, {(schema, key): value for schema, key, value in wanted})
    _reject_duplicates(plan)
    return plan


def _external(plan, paths, adapter, text, system, wanted):
    for item in adapter.link:
        path = paths.root(item.get("root", "config")) / relative(
            f"{adapter.name}: link.path", text(item["path"], "link.path"))
        pinned = item.get("pin", "current") == "generation"
        root = paths.generations / plan.generation if pinned else paths.current
        old = os.readlink(path) if path.is_symlink() else None
        if (old is not None or path.exists()) and not owned(paths, old) and not _left_over(path, old):
            plan.problems.append(f"{adapter.name}: {path} exists and is not managed by the engine")
        elif _in_repo(path.parent):
            plan.problems.append(f"{adapter.name}: {path} would be created inside the repository")
        elif _escapes(paths, path.parent):
            plan.problems.append(f"{adapter.name}: {path} leads outside --home")
        plan.links.append([str(path), old, str(root / adapter.name / item["to"])])
    for kind, item in adapter.edits:
        path = paths.root(item.get("root", "config")) / relative(
            f"{adapter.name}: {kind}.file", text(item["file"], f"{kind}.file"))
        if _in_repo(path):
            plan.problems.append(f"{adapter.name}: {path} resolves into the repository")
        elif _escapes(paths, path):
            plan.problems.append(f"{adapter.name}: {path} leads outside --home")
        content = read_text(path) or ""
        for section, key, source in edits_of(kind, item):
            where = f"{adapter.name}: {kind} {section}/{key}"
            value = text(source, f"{kind} {section}/{key}")
            if "\n" in value or "\r" in value:
                raise ConfigError(f"{where}: value has a line break")
            if kind == "json" and not _is_json(value):
                raise ConfigError(f"{where}: not a JSON value: {value}")
            try:
                old = editor(path).get(content, section, key)
            except ConfigError as error:
                plan.problems.append(f"{adapter.name}: cannot edit {path}: {error}")
                break
            plan.ini.append([str(path), section, key, old, value])
    for item in adapter.gsettings:
        where = f"{adapter.name}: {item['key']}"
        value = text(item["value"], item["key"])
        old = system.gsettings_get(item["schema"], item["key"])
        factory, last = item.get("factory"), wanted.get((item["schema"], item["key"]))
        if factory:
            plan.wanted.append([item["schema"], item["key"], value])
        if item.get("merge"):
            value = _merged(where, old, value, factory, last)
        elif factory and _chosen(old, factory, last):
            value = old
        else:
            value = _gvariant(where, value, item.get("type", "string"))
            value = old if same_value(old, value) else value
        plan.gsettings.append([item["schema"], item["key"], old, value])
    for item in adapter.reload:
        command = [text(part, "reload.command") for part in item["command"]]
        plan.reloads.append([command, item.get("ok_codes", [0]), item.get("apply_only", False),
                             item.get("timeout", 10)])
    if adapter.restart:
        plan.restart.append(adapter.restart)


def _is_json(value):
    try:
        json.loads(value)
    except ValueError:
        return False
    return True


def _in_repo(path):
    real = Path(os.path.realpath(path))
    return real == REPO_DIR or REPO_DIR in real.parents


def _left_over(path, target):
    """A link to a file this repository used to have, before it was generated."""
    return target is not None and not path.exists() and _in_repo(Path(target))


def _escapes(paths, path):
    """A separate home must stay separate, even if it contains symlinks."""
    return not paths.live and paths.home not in Path(os.path.realpath(path)).parents


def _reject_duplicates(plan):
    seen = set()
    for change in [("link", l[0]) for l in plan.links] + [("ini", *i[:3]) for i in plan.ini] \
            + [("gsettings", *g[:2]) for g in plan.gsettings]:
        if change in seen:
            raise ConfigError(f"two adapters manage the same target: {' '.join(change[1:])}")
        seen.add(change)
