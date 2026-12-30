"""The Spicetify and BetterDiscord update tasks, with stand-ins for every command they call.

Run: python3 tests/system_update_test.py
"""
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "hyprland/scripts/system-update"
TABLE = "CHANNEL  VERSION  TYPE    BD INJECTED  PATH\nDiscord  1.0.177  native  {}  {}/my discord/resources"


class Tasks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="system-update-")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.apps = self.home / "spotify/Apps"
        self.command("pacman", "exit 1")     # nothing is owned by a package
        self.command("pgrep", "exit 1")      # nothing is running
        for name in ("sudo", "paru", "npm", "uv", "pipx", "notify-send"):
            self.command(name, "exit 0")

    def command(self, name, body):
        file = self.bin / name
        file.write_text(f'#!/usr/bin/env bash\necho "{name} $*" >> "$HOME/calls"\n{body}\n')
        file.chmod(0o755)

    def file(self, name, text="mine"):
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def spotify(self, patched, update="true", apply='mkdir "$HOME/spotify/Apps/xpui"'):
        self.apps.mkdir(parents=True)
        if patched:
            (self.apps / "xpui").mkdir()
        else:
            (self.apps / "xpui.spa").touch()
        self.file(".config/spicetify/config-xpui.ini")
        self.command("spicetify", 'case "$*" in\n"config spotify_path") echo "\\$HOME/spotify/";;\n'
                     f'*update) {update};;\n*"backup apply") {apply};;\n*) exit 9;;\nesac')

    def discord(self, injected="yes", update="true", install="true", discover=None):
        self.file(".config/BetterDiscord/data/betterdiscord.asar")
        discover = discover or f"cat <<'T'\n{TABLE.format(injected, self.home)}\nT\n"
        self.command("bdcli", f'case "$1" in\nupdate) {update};;\ndiscover) {discover};;\n'
                     f'install) {install};;\n*) exit 9;;\nesac')

    def run_shell(self, code):
        return subprocess.run(
            ["bash", "-c", f'for f in common checks updates apps cleanup menu; do source "{SCRIPTS}/lib/$f.sh"; done\n'
                           f'init_logging\n{code}\nfor k in "${{ORDER[@]}}"; do echo "RESULT $k=${{RESULTS[$k]}}"; done'],
            capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
            env={"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin", "XDG_RUNTIME_DIR": str(self.home)})

    def results(self, code):
        return dict(re.findall(r"RESULT (\w+)=(.*)", self.run_shell(code).stdout))

    def calls(self, name):
        file = self.home / "calls"
        return [line for line in file.read_text().splitlines() if line.startswith(name + " ")] if file.exists() else []

    # Spicetify

    def test_spicetify_missing(self):
        self.assertEqual(self.results("update_spicetify"), {"spicetify": "SKIP: not installed"})

    def test_spicetify_never_set_up(self):
        self.command("spicetify", "exit 0")
        self.assertEqual(self.results("update_spicetify"), {"spicetify": "SKIP: not set up"})
        self.assertEqual(self.calls("spicetify"), [])

    def test_spotify_missing(self):
        self.spotify(patched=True)
        (self.apps / "xpui").rmdir()
        self.apps.rmdir()
        self.assertEqual(self.results("update_spicetify"), {"spicetify": "SKIP: Spotify not found"})

    def test_patched_spotify_is_left_alone(self):
        self.spotify(patched=True)
        self.assertEqual(self.results("update_spicetify"), {"spicetify": "OK"})
        self.assertNotIn("backup apply", " ".join(self.calls("spicetify")))

    def test_updated_spotify_is_patched_again(self):
        self.spotify(patched=False)
        self.assertEqual(self.results("update_spicetify"), {"spicetify": "OK"})
        self.assertIn("spicetify --no-restart backup apply", self.calls("spicetify"))

    def test_failed_patch_is_reported(self):
        self.spotify(patched=False, apply="exit 1")
        self.assertIn("FAIL", self.results("update_spicetify")["spicetify"])

    def test_patch_that_claims_success_is_checked(self):
        self.spotify(patched=False, apply="true")
        self.assertEqual(self.results("update_spicetify")["spicetify"], "FAIL: Spotify is still not patched")

    def test_no_network_is_reported_but_spotify_is_still_patched(self):
        self.spotify(patched=False, update='echo "error Cannot fetch latest release info"')  # exits with 0
        self.assertIn("FAIL: could not update", self.results("update_spicetify")["spicetify"])
        self.assertTrue((self.apps / "xpui").is_dir())

    def test_open_spotify_is_not_restarted(self):
        self.spotify(patched=True)
        self.command("pgrep", '[ "$2" = spotify ]')
        self.assertIn("WARN", self.results("update_spicetify")["spicetify"])
        self.assertEqual(self.calls("spicetify"), ["spicetify config spotify_path"])

    def test_packaged_spicetify_does_not_update_itself(self):
        self.spotify(patched=True)
        self.command("pacman", "exit 0")
        self.assertEqual(self.results("update_spicetify"), {"spicetify": "OK"})
        self.assertEqual(self.calls("spicetify"), ["spicetify config spotify_path"])

    # BetterDiscord

    def test_betterdiscord_missing(self):
        self.assertEqual(self.results("update_betterdiscord"), {"betterdiscord": "SKIP: not installed"})

    def test_betterdiscord_never_set_up(self):
        self.command("bdcli", "exit 0")
        self.assertEqual(self.results("update_betterdiscord"), {"betterdiscord": "SKIP: not set up"})
        self.assertEqual(self.calls("bdcli"), [])

    def test_injected_discord_is_left_alone(self):
        self.discord()
        self.assertEqual(self.results("update_betterdiscord"), {"betterdiscord": "OK"})
        self.assertNotIn("install --path", " ".join(self.calls("bdcli")))

    def test_updated_discord_gets_it_back(self):
        self.discord(injected="no ")
        self.assertEqual(self.results("update_betterdiscord"), {"betterdiscord": "OK"})
        self.assertIn(f"bdcli install --path {self.home}/my discord/resources", self.calls("bdcli"))

    def test_open_discord_is_not_killed(self):
        self.discord(injected="no ")
        self.command("pgrep", '[ "$2" = Discord ]')
        self.assertIn("WARN", self.results("update_betterdiscord")["betterdiscord"])
        self.assertNotIn("install --path", " ".join(self.calls("bdcli")))

    def test_each_betterdiscord_failure_is_reported(self):
        for case in ({"update": "exit 1"}, {"injected": "no ", "install": "exit 1"}, {"discover": "exit 1"}):
            with self.subTest(case):
                self.discord(**case)
                self.assertIn("FAIL", self.results("update_betterdiscord")["betterdiscord"])

    # Both

    def test_a_failure_does_not_stop_the_rest(self):
        self.spotify(patched=False, apply="exit 1")
        self.discord(update="exit 1")
        self.command("uv", 'echo tool')
        results = self.results("run_updates")
        self.assertIn("FAIL", results["spicetify"])
        self.assertIn("FAIL", results["betterdiscord"])
        self.assertEqual((results["paru"], results["uv"]), ("OK", "OK"))

    def test_user_files_are_not_touched(self):
        self.spotify(patched=False)
        self.discord(injected="no ")
        files = [self.file(".config/" + name) for name in (
            "spicetify/Extensions/a.js", "spicetify/Themes/x/user.css", "spicetify/CustomApps/m/index.js",
            "BetterDiscord/plugins/p.plugin.js", "BetterDiscord/themes/t.theme.css",
            "BetterDiscord/data/stable/custom.css")]
        self.run_shell("run_updates")
        for file in files:
            self.assertEqual(file.read_text(), "mine")

    def test_the_menu_offers_both(self):
        output = self.run_shell('printf "%s\\n" "${TASKS[@]}"; declare -F').stdout
        for task in re.findall(r"^\w+\|[^|]+\|(\w+)\|[01]$", output, re.M):
            self.assertIn(f"declare -f {task}\n", output)
        self.assertRegex(output, r"(?m)^spicetify\|.*\|update_spicetify\|1$")
        self.assertRegex(output, r"(?m)^betterdiscord\|.*\|update_betterdiscord\|1$")


if __name__ == "__main__":
    unittest.main()
