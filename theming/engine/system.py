"""Access to the running desktop: gsettings, reload commands, lookups."""
import os
import shutil
import subprocess

from .errors import ThemeError

SESSION_VARIABLES = ("DBUS_SESSION_BUS_ADDRESS", "DISPLAY", "WAYLAND_DISPLAY",
                     "HYPRLAND_INSTANCE_SIGNATURE", "XDG_RUNTIME_DIR")


class System:
    def __init__(self, paths):
        self.live = paths.live
        self.env = dict(os.environ)
        if not self.live:
            # Without this, dconf would still write to the real session.
            for name in SESSION_VARIABLES:
                self.env.pop(name, None)
            self.env.update(HOME=str(paths.home), XDG_CONFIG_HOME=str(paths.config),
                            XDG_DATA_HOME=str(paths.data), GSETTINGS_BACKEND="keyfile")

    def _run(self, command, timeout=10):
        try:
            return subprocess.run(command, env=self.env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ThemeError(f"{command[0]}: {error}") from None

    def gsettings_get(self, schema, key):
        result = self._run(["gsettings", "get", schema, key])
        if result.returncode:
            raise ThemeError(f"cannot read {schema} {key}: {result.stderr.strip()}")
        return result.stdout.strip()

    def gsettings_set(self, schema, key, value):
        result = self._run(["gsettings", "set", schema, key, value])
        if result.returncode:
            raise ThemeError(f"cannot set {schema} {key}: {result.stderr.strip()}")

    def reload(self, command, ok_codes, timeout=10):
        """Returns a warning, or None. Never touches a session we were told to avoid."""
        if not self.live or not self.which(command[0]):
            return None
        try:
            result = self._run(command, timeout)
        except ThemeError as error:
            return str(error)
        if result.returncode in ok_codes:
            return None
        return f"{' '.join(command)} exited with {result.returncode}: {result.stderr.strip()}"

    def which(self, name):
        return shutil.which(name)

    def session_environment(self):
        """Names set here or in the systemd user manager. Values are not kept."""
        names = set(os.environ)
        if self.live and self.which("systemctl"):
            result = self._run(["systemctl", "--user", "show-environment"])
            names.update(line.partition("=")[0] for line in result.stdout.splitlines())
        return names

    def font_family(self, family):
        """The family fontconfig would really use, or None if it cannot be asked."""
        if not self.which("fc-match"):
            return None
        return self._run(["fc-match", "-f", "%{family}", family]).stdout
