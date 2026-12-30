"""Adapter manifests: what one application needs, described as data."""
import importlib.util
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .config import NAME, check_keys, check_schema, read_toml
from .errors import ConfigError

ROOTS = ("config", "data", "home")
TABLES = ("render", "link", "ini", "json", "css_import", "gsettings", "reload", "requires", "conflicts_env")


def relative(where, value):
    """Reject anything that could escape its root directory."""
    path = PurePosixPath(value) if isinstance(value, str) else None
    if path is None or not path.parts or path.is_absolute() or ".." in path.parts:
        raise ConfigError(f"{where}: expected a relative path without '..', got {value!r}")
    return str(path)


def _text(where, item, *keys):
    for key in keys:
        if key in item and (not isinstance(item[key], str) or not item[key].strip()):
            raise ConfigError(f"{where}.{key}: expected text, got {item[key]!r}")


def _strings(where, value):
    if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{where}: expected a non-empty list of strings")


def _suffix(where, value, suffix):
    if not value.endswith(suffix):  # the suffix selects the editor, see editors.py
        raise ConfigError(f"{where}: expected a name ending in {suffix}")


@dataclass(frozen=True)
class Adapter:
    name: str
    path: Path
    description: str
    detect: str
    enabled: bool
    options: dict
    restart: str = ""
    filters: dict = field(default_factory=dict)
    render: list = field(default_factory=list)
    link: list = field(default_factory=list)
    ini: list = field(default_factory=list)
    json: list = field(default_factory=list)
    css_import: list = field(default_factory=list)
    gsettings: list = field(default_factory=list)
    reload: list = field(default_factory=list)
    requires: list = field(default_factory=list)
    conflicts_env: list = field(default_factory=list)

    @property
    def edits(self):
        """Every change to a file that belongs to the application: (kind, item)."""
        return [(kind, item) for kind in ("ini", "json", "css_import") for item in getattr(self, kind)]

    @classmethod
    def load(cls, path):
        name, where = path.name, f"adapter {path.name}"
        if not NAME.fullmatch(name):
            raise ConfigError(f"{where}: invalid directory name")
        data = read_toml(path / "adapter.toml")
        check_keys(where, data, ("schema", "description", "detect", "enabled", "options", "restart") + TABLES,
                   ("schema", "description"))
        check_schema(where, data)
        for table in TABLES:
            if not isinstance(data.get(table, []), list):
                raise ConfigError(f"{where}: {table} must use [[{table}]]")
        _text(where, data, "description", "detect", "restart")
        if not isinstance(data.get("enabled", True), bool):
            raise ConfigError(f"{where}: enabled: expected true or false")
        if not isinstance(data.get("options", {}), dict):
            raise ConfigError(f"{where}: options: expected a table")
        cls._check_tables(where, path, data)
        return cls(name, path, data["description"], data.get("detect", ""),
                   data.get("enabled", True), data.get("options", {}), data.get("restart", ""),
                   cls._plugin(path),
                   **{table: data.get(table, []) for table in TABLES})

    @staticmethod
    def _check_tables(where, path, data):
        outputs = set()
        for item in data.get("render", []):
            check_keys(f"{where}: render", item, ("template", "output"), ("template", "output"))
            template = path / relative(f"{where}: template", item["template"])
            if not template.is_file():
                raise ConfigError(f"{where}: template not found: {item['template']}")
            output = relative(f"{where}: output", item["output"])
            if output in outputs:
                raise ConfigError(f"{where}: duplicate output {output}")
            outputs.add(output)
        for item in data.get("link", []):
            check_keys(f"{where}: link", item, ("root", "path", "to", "pin"), ("path", "to"))
            _text(f"{where}: link", item, "path")
            to = relative(f"{where}: link.to", item["to"])
            if not any(o == to or o.startswith(f"{to}/") for o in outputs):
                raise ConfigError(f"{where}: link.to {to!r} is not a rendered output")
            if item.get("pin", "current") not in ("current", "generation"):
                raise ConfigError(f"{where}: link.pin must be 'current' or 'generation'")
        for item in data.get("ini", []):
            check_keys(f"{where}: ini", item, ("root", "file", "set"), ("file", "set"))
            _text(f"{where}: ini", item, "file")
            check_keys(f"{where}: ini.set", item["set"], item["set"])
            for section, keys in item["set"].items():
                check_keys(f"{where}: ini.set.{section}", keys, keys)
                if not all(isinstance(value, str) for value in keys.values()):
                    raise ConfigError(f"{where}: ini.set.{section}: values must be strings")
        for item in data.get("json", []):
            check_keys(f"{where}: json", item, ("root", "file", "set"), ("file", "set"))
            _text(f"{where}: json", item, "file")
            check_keys(f"{where}: json.set", item["set"], item["set"])
            _text(f"{where}: json.set", item["set"], *item["set"])
            _suffix(f"{where}: json.file", item["file"], ".json")
        for item in data.get("css_import", []):
            check_keys(f"{where}: css_import", item, ("root", "file", "name"), ("file", "name"))
            _text(f"{where}: css_import", item, "file", "name")
            relative(f"{where}: css_import.name", item["name"])
            _suffix(f"{where}: css_import.file", item["file"], ".css")
        for item in data.get("ini", []):
            if item["file"].endswith((".json", ".css")):
                raise ConfigError(f"{where}: ini.file: {item['file']} is not an INI file")
        for item in (i for table in ("link", "ini", "json", "css_import") for i in data.get(table, [])):
            if item.get("root", "config") not in ROOTS:
                raise ConfigError(f"{where}: root must be one of {', '.join(ROOTS)}")
        for item in data.get("gsettings", []):
            check_keys(f"{where}: gsettings", item, ("schema", "key", "value", "type", "merge", "factory"),
                       ("schema", "key", "value"))
            _text(f"{where}: gsettings", item, "schema", "key", "value", "factory")
            if item.get("type", "string") not in ("string", "int", "numbers"):
                raise ConfigError(f"{where}: gsettings.type must be 'string', 'int' or 'numbers'")
            if not isinstance(item.get("merge", False), bool):
                raise ConfigError(f"{where}: gsettings.merge: expected true or false")
        for item in data.get("reload", []):
            check_keys(f"{where}: reload", item, ("command", "ok_codes", "apply_only", "timeout"),
                       ("command",))
            _strings(f"{where}: reload.command", item["command"])
            codes = item.get("ok_codes", [0])
            if not isinstance(codes, list) or not all(type(code) is int for code in codes):
                raise ConfigError(f"{where}: reload.ok_codes: expected a list of numbers")
            if not isinstance(item.get("apply_only", False), bool):
                raise ConfigError(f"{where}: reload.apply_only: expected true or false")
            if type(item.get("timeout", 10)) is not int or not 1 <= item.get("timeout", 10) <= 300:
                raise ConfigError(f"{where}: reload.timeout: expected 1 to 300 seconds")
        for item in data.get("requires", []):
            check_keys(f"{where}: requires", item, ("path", "command", "package"), ("package",))
            _text(f"{where}: requires", item, "path", "command", "package")
            if ("path" in item) == ("command" in item):
                raise ConfigError(f"{where}: requires needs exactly one of path or command")
        for item in data.get("conflicts_env", []):
            check_keys(f"{where}: conflicts_env", item, ("name", "reason"), ("name", "reason"))
            _text(f"{where}: conflicts_env", item, "name", "reason")

    @staticmethod
    def _plugin(path):
        """Optional plugin.py with a FILTERS dict, visible to this adapter only."""
        source = path / "plugin.py"
        if not source.exists():
            return {}
        spec = importlib.util.spec_from_file_location(f"theme_adapter_{path.name}", source)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception as error:
            raise ConfigError(f"adapter {path.name}: plugin.py failed: {error!r}") from None
        if not isinstance(getattr(module, "FILTERS", None), dict):
            raise ConfigError(f"adapter {path.name}: plugin.py must define a FILTERS dict")
        return module.FILTERS


def load_adapters(directory):
    return [Adapter.load(p.parent) for p in sorted(directory.glob("*/adapter.toml"))]
