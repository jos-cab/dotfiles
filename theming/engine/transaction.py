"""Apply a plan, undo it, and recover from an interruption.

A journal with the old and new value of every external change is written before
the first one. Undoing only touches a value that is still the one we wrote, so
later edits by the user survive.
"""
import fcntl
import json
import os
from contextlib import contextmanager
from pathlib import Path

from . import tomledit
from .editors import editor
from .errors import ConfigError, ConflictError, ThemeError
from .fsutil import link_atomic, make_dirs, read_text, write_atomic
from .jsonedit import json_text, revert, same_value, stored_json
from .store import Store


class Transactions:
    def __init__(self, paths, system):
        self.paths, self.system, self.store = paths, system, Store(paths)

    @contextmanager
    def lock(self):
        self.paths.state.mkdir(parents=True, exist_ok=True)
        with open(self.paths.state / "lock", "w", encoding="utf-8") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ThemeError("another theme command is running") from None
            yield

    # -- journals ---------------------------------------------------------

    def wanted(self):
        """What the theme in use asked for, see Plan.wanted."""
        done = [journal for journal in self.history() if journal["state"] == "done"]
        return done[-1].get("wanted", []) if done else []

    def journals(self):
        return sorted(self.paths.journals.glob("[0-9]*.json"))

    @staticmethod
    def _read(path):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ThemeError(f"unreadable journal {path}: {error}") from None

    @staticmethod
    def _write(path, journal):
        write_atomic(path, json.dumps(journal, indent=1))

    def history(self):
        return [self._read(path) for path in self.journals()]

    # -- applying ---------------------------------------------------------

    def recover(self):
        """Undo an apply or finish a rollback that was cut short."""
        messages = []
        for path in reversed(self.journals()):
            journal = self._read(path)
            if journal["state"] == "pending":
                kept = self._undo(journal)
                path.unlink()
                messages += self._reload(self._reloads_after(journal))
                messages.append(f"recovered from an interrupted change ({journal['theme']['id']})")
                messages += [f"kept your change: {item}" for item in kept]
        return messages

    def apply(self, plan):
        """Returns (changed, warnings). Call with the lock held, after recover()."""
        if plan.problems:
            raise ConflictError("cannot apply:\n  " + "\n  ".join(plan.problems))
        if plan.is_noop(self.store.current_id()):
            if self.store.intact(plan.generation, plan.files):
                return False, self._reload(plan.reloads)  # for a program that was busy the last time
            self.store.commit(plan.files)  # same theme, but its files were damaged
            return True, self._reload(plan.reloads)
        self.store.commit(plan.files)
        journal = {
            "schema": 1, "state": "pending", "theme": plan.theme,
            "current": [self.store.current_id(), plan.generation],
            "links": plan.links, "ini": plan.ini, "gsettings": plan.gsettings,
            "wanted": plan.wanted,
            "reloads": plan.reloads, "config": self._config_entry(plan.config),
            "new_files": sorted({i[0] for i in plan.ini if not os.path.exists(i[0])}),
            "new_sections": self._new_sections(plan), "new_dirs": self._new_dirs(plan),
        }
        names = [int(path.stem) for path in self.journals()]
        path = self.paths.journals / f"{max(names, default=0) + 1:08}.json"
        self._write(path, journal)
        try:
            self._do(plan)
            journal["state"] = "done"
            self._write(path, journal)
        except BaseException:
            journal["state"] = "pending"
            self._undo(journal)
            path.unlink(missing_ok=True)
            raise
        return True, self._reload(plan.reloads)

    def _reload(self, reloads):
        warnings = [self.system.reload(command, codes, *timeout) for command, codes, _, *timeout in reloads]
        return [warning for warning in warnings if warning]

    def _reloads_after(self, undone):
        """What to run once `undone` is reverted.

        The theme now active knows its own commands. Without one, only commands
        that merely say "read your files again" are right, not `apply_only` ones.
        """
        active = undone["current"][0]
        for journal in reversed(self.history()):
            if journal["state"] == "done" and journal["current"][1] == active:
                extra = [r for r in undone["reloads"] if not r[2]]
                return journal["reloads"] + [r for r in extra if r not in journal["reloads"]]
        return [r for r in undone["reloads"] if not r[2]]

    @staticmethod
    def _config_entry(config):
        if not config or config["old"] == config["new"]:
            return None
        return {"path": config["path"], "edits": config["edits"],
                "created": config["new"] if config["old"] is None else None}

    @staticmethod
    def _new_sections(plan):
        found = []
        for file, section, *_ in plan.ini:
            if [file, section] not in found and not editor(file).has_section(read_text(file) or "", section):
                found.append([file, section])
        return found

    @staticmethod
    def _new_dirs(plan):
        found = set()
        config = [plan.config["path"]] if plan.config else []
        for file in [link[0] for link in plan.links] + [item[0] for item in plan.ini] + config:
            parent = Path(file).parent
            while not parent.exists():
                found.add(str(parent))
                parent = parent.parent
        return sorted(found, key=len, reverse=True)

    def _do(self, plan):
        for path, _, new in plan.links:
            make_dirs(Path(path).parent)
            link_atomic(Path(path), new)
        # Switch before writing INI files: some apps watch those and re-read
        # the generated files as soon as they change.
        self.store.select(plan.generation)
        for file in dict.fromkeys(item[0] for item in plan.ini):
            text = read_text(file) or ""
            for _, section, key, _, new in (i for i in plan.ini if i[0] == file):
                text = editor(file).put(text, section, key, new)
            write_atomic(Path(file), text)  # even if unchanged, to notify watchers
        for schema, key, old, new in plan.gsettings:
            if old != new:
                self.system.gsettings_set(schema, key, new)
        if plan.config and plan.config["old"] != plan.config["new"]:
            write_atomic(Path(plan.config["path"]), plan.config["new"])

    # -- undoing ----------------------------------------------------------

    def rollback(self):
        """Undo the latest apply. Returns (active theme id or None, kept edits, warnings)."""
        paths = self.journals()
        if not paths:
            raise ThemeError("nothing to roll back")
        journal = self._read(paths[-1])
        journal["state"] = "pending"  # so a crash here is finished by recover()
        self._write(paths[-1], journal)
        kept = self._undo(journal)
        paths[-1].unlink()
        active = self.store.current_id()
        return (self.store.manifest(active).get("theme", {}).get("id") if active else None), kept, \
            self._reload(self._reloads_after(journal))

    def _undo(self, journal):
        kept = []
        if self.store.current_id() == journal["current"][1]:
            self.store.select(journal["current"][0])
        for path, old, new in journal["links"]:
            self._undo_link(Path(path), old, new, kept)
        for file in dict.fromkeys(item[0] for item in journal["ini"]):
            self._undo_ini(file, journal, kept)
        for schema, key, old, new in journal["gsettings"]:
            now = self.system.gsettings_get(schema, key)
            if same_value(now, new) and now != old:
                self.system.gsettings_set(schema, key, old)
            elif now != old:
                back = self._undo_json(now, old, new)
                if back is None:
                    kept.append(f"gsettings {key}")
                elif back != now:
                    self.system.gsettings_set(schema, key, back)
        if journal.get("config"):
            self._undo_config(journal["config"], kept)
        for directory in journal["new_dirs"]:
            try:
                os.rmdir(directory)
            except OSError:
                pass  # in use, or never created
        return kept

    @staticmethod
    def _undo_json(now, old, new):
        """For applications that rewrite all of their JSON: undo only our parts of it."""
        try:
            values = [stored_json(text) for text in (now, old, new)]
        except (SyntaxError, TypeError, ValueError):
            return None
        if not all(isinstance(value, dict) for value in values):
            return None
        after = revert(*values)
        return now if after == values[0] else json_text(after)

    @staticmethod
    def _undo_config(config, kept):
        path = Path(config["path"])
        text = read_text(path)
        if text is None:
            return
        if text == config["created"]:
            path.unlink()
            return
        for table, key, old, new in config["edits"]:
            try:
                now = tomledit.get(text, table, key)
                if now == new and now != old:
                    text = tomledit.drop(text, table, key) if old is None else \
                        tomledit.put(text, table, key, old)
                elif now not in (old, new):
                    kept.append(f"{path}: {table}.{key}")
            except (ConfigError, ValueError):  # edited into something we cannot change safely
                kept.append(f"{path}: {table}.{key}")
        write_atomic(path, text)

    @staticmethod
    def _undo_link(path, old, new, kept):
        now = os.readlink(path) if path.is_symlink() else None
        if now == new and now != old:
            if old is None:
                path.unlink()
            else:
                link_atomic(path, old)
        elif now != old or (now is None and path.exists()):
            kept.append(str(path))

    @staticmethod
    def _undo_ini(file, journal, kept):
        text, edit = read_text(file), editor(file)
        if text is None:
            if file not in journal["new_files"]:
                kept.append(f"{file} (deleted)")
            return
        for _, section, key, old, new in (i for i in journal["ini"] if i[0] == file):
            try:
                now = edit.get(text, section, key)
            except ConfigError:  # edited into something we cannot change safely
                kept.append(f"{file}: {section}/{key}")
                continue
            if now == old:
                continue
            if now != new:
                kept.append(f"{file}: {section}/{key}")
            elif old is None:
                text = edit.drop(text, section, key)
            else:
                text = edit.put(text, section, key, old)
        for _, section in (s for s in journal["new_sections"] if s[0] == file):
            text = edit.drop_section_if_empty(text, section)
        if file in journal["new_files"] and not text.strip():
            Path(os.path.realpath(file)).unlink()  # not a symlink the user made
        else:
            write_atomic(Path(file), text)
