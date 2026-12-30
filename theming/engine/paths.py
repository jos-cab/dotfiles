"""Every location the engine reads or writes."""
import os
import pwd
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigError

THEMING_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = THEMING_DIR.parent


def _inside(path, parent):
    return path == parent or parent in path.parents


@dataclass(frozen=True)
class Paths:
    home: Path
    config: Path
    data: Path
    state: Path
    live: bool
    source: Path = THEMING_DIR

    @classmethod
    def detect(cls, home=None):
        """Real locations, or a self-contained tree when `home` is given.

        XDG_* variables are ignored for an explicit home: shells often export
        them as absolute paths, which would point back at the real account.
        """
        real = Path(pwd.getpwuid(os.getuid()).pw_dir).resolve()
        if home is None:
            base = Path.home()

            def xdg(name, default):
                value = os.environ.get(name, "")
                return Path(value) if value.startswith("/") else base / default

            return cls(base, xdg("XDG_CONFIG_HOME", ".config"),
                       xdg("XDG_DATA_HOME", ".local/share"),
                       xdg("XDG_STATE_HOME", ".local/state") / "dotfiles-theme", True)
        base = Path(home).resolve()
        if _inside(real, base):
            raise ConfigError(f"--home must not be or contain the real home directory: {base}")
        for name in (".config", ".config/dotfiles-theme", ".local/share",
                     ".local/share/dotfiles-theme", ".local/state", ".local/state/dotfiles-theme"):
            if (base / name).resolve() != base / name:
                raise ConfigError(f"--home contains a symlinked {name}")
        for name in (".config", ".local"):
            if _inside(base, real / name):
                raise ConfigError(f"--home must not be inside {real / name}")
        if _inside(base, REPO_DIR):
            raise ConfigError("--home must not be inside the repository")
        return cls(base, base / ".config", base / ".local/share",
                   base / ".local/state/dotfiles-theme", False)

    @property
    def generations(self):
        return self.state / "generations"

    @property
    def current(self):
        return self.state / "current"

    @property
    def journals(self):
        return self.state / "journals"

    @property
    def user_config(self):
        return self.config / "dotfiles-theme/config.toml"

    @property
    def user_presets(self):
        return self.data / "dotfiles-theme/palettes"

    def root(self, name):
        return {"home": self.home, "config": self.config, "data": self.data}[name]
