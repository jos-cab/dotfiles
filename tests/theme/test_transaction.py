import json
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from support import DEMO, USER_CONF, Sandbox

from engine import cssedit, ini, jsonedit, tomledit
from engine.errors import ConfigError, ThemeError


class Rollback(Sandbox):
    def test_apply_sets_everything(self):
        self.apply()
        theme = self.paths.config / "demo/theme.conf"
        self.assertEqual(theme.read_text(), "bg=#2e3440 accent=#b792b0\n")
        text = (self.paths.config / "demo/app.conf").read_text()
        self.assertIn("icons=Papirus-Dark\nkeep = this", text)
        self.assertTrue(text.startswith("# mine\n[Look]\n"))
        self.assertEqual(self.system.gsettings_get("", "icon-theme"), "'Papirus-Dark'")
        self.assertEqual(self.system.reloaded, [["demo", "reload"]])

    def test_applying_again_tells_programs_again(self):
        """One may have been too busy the first time, like Brave while it is open."""
        self.apply()
        self.system.reloaded.clear()
        self.assertEqual(self.apply()[0], False)
        self.assertEqual(self.system.reloaded, [["demo", "reload"]])

    def test_ini_keys_before_any_section(self):
        for text in ("", "a=1\n", "a=1\n[Look]\ncolour=x\n", "[Look]\ncolour=x\n", "colour = old\n[Look]\ncolour=x\n"):
            with self.subTest(text):
                old = ini.get(text, "", "colour")
                after = ini.put(text, "", "colour", '"new"')
                self.assertEqual(ini.get(after, "", "colour"), '"new"')
                self.assertEqual(ini.get(after, "Look", "colour"), ini.get(text, "Look", "colour"))
                back = ini.drop(after, "", "colour") if old is None else ini.put(after, "", "colour", old)
                self.assertEqual(back.replace("colour =", "colour="), text.replace("colour = ", "colour="))

    def test_rollback_is_exact_at_every_level(self):
        states = [self.state()]
        for theme in ("nord", "dracula", "nord"):
            self.apply(theme)
            states.append(self.state())
        states.pop()
        while states:
            _, kept = self.rollback()
            self.assertEqual((self.state(), kept), (states.pop(), []))
        self.assertEqual((self.paths.config / "demo/app.conf").read_text(), USER_CONF)
        with self.assertRaisesRegex(ThemeError, "nothing to roll back"):
            self.rollback()

    def test_failure_on_first_and_later_applies_restores_everything(self):
        for key in ("icon-theme", "cursor-size"):
            for earlier in (None, "dracula"):
                with self.subTest(key=key, earlier=earlier), \
                        tempfile.TemporaryDirectory() as tmp:
                    self.make(Path(tmp).resolve())
                    if earlier:
                        self.apply(earlier)
                    self.system.gsettings_set("", "icon-theme", "'x'")
                    self.system.gsettings_set("", "cursor-size", "11")
                    before = self.state()
                    self.system.fail_on = key
                    with self.assertRaisesRegex(ThemeError, "injected"):
                        self.apply("nord")
                    self.assertEqual(before, self.state())
                    self.assertEqual(len(self.transactions().journals()), 1 if earlier else 0)

    def test_failed_apply_does_not_consume_a_rollback(self):
        self.apply("nord")
        nord = self.state()
        self.apply("dracula")
        self.system.gsettings_set("", "icon-theme", "'x'")
        self.system.fail_on = "icon-theme"
        with self.assertRaises(ThemeError):
            self.apply("gruvbox-dark")
        self.system.gsettings_set("", "icon-theme", "'Papirus-Dark'")
        self.assertEqual(self.rollback()[0], "nord")
        self.assertEqual(self.state(), nord)

    def test_rollback_reloads_applications(self):
        manifest = DEMO + '[[reload]]\ncommand = ["use", "{{ theme.id }}"]\napply_only = true\n'
        self.adapter("demo", manifest)
        self.apply("nord")
        self.apply("dracula")
        self.system.reloaded.clear()
        self.rollback()
        self.assertEqual(self.system.reloaded, [["demo", "reload"], ["use", "nord"]])
        self.system.reloaded.clear()
        self.rollback()  # nothing active: must not mention the theme just removed
        self.assertEqual(self.system.reloaded, [["demo", "reload"]])

    def test_dangling_symlink_made_by_the_user_survives(self):
        link = self.paths.config / "fresh/new.conf"
        link.parent.mkdir()
        link.symlink_to(self.home / "later.conf")
        before = self.state()
        self.apply()
        self.assertTrue((self.home / "later.conf").exists())
        self.rollback()
        self.assertEqual(before, self.state())

    def test_only_one_command_at_a_time(self):
        with self.transactions().lock(), self.assertRaisesRegex(ThemeError, "another"):
            self.apply()


class UserEdits(Sandbox):
    def edit(self, old, new):
        path = self.paths.config / "demo/app.conf"
        path.write_text(path.read_text().replace(old, new))
        return path

    def test_unrelated_edits_survive(self):
        self.apply()
        path = self.edit("keep = this", "keep = changed\nadded=1")
        _, kept = self.rollback()
        self.assertEqual(kept, [])
        self.assertEqual(path.read_text(), USER_CONF.replace("this", "changed\nadded=1"))

    def test_edits_to_managed_values_survive_and_are_reported(self):
        self.apply()
        path = self.edit("icons=Papirus-Dark", "icons=chosen-later")
        self.system.gsettings_set("", "icon-theme", "'chosen-later'")
        _, kept = self.rollback()
        self.assertIn("icons=chosen-later", path.read_text())
        self.assertNotIn("scheme=", path.read_text())
        self.assertEqual(self.system.gsettings_get("", "icon-theme"), "'chosen-later'")
        self.assertEqual(kept, [f"{path}: Look/icons", "gsettings icon-theme"])

    def test_link_replaced_by_the_user_survives(self):
        self.apply()
        link = self.paths.config / "demo/theme.conf"
        link.unlink()
        link.write_text("mine")
        _, kept = self.rollback()
        self.assertEqual((link.read_text(), kept), ("mine", [str(link)]))

    def test_new_file_survives_if_the_user_added_to_it(self):
        self.apply()
        path = self.paths.config / "fresh/new.conf"
        path.write_text(path.read_text() + "mine=1\n")
        self.rollback()
        self.assertEqual(path.read_text(), "[Look]\nmine=1\n")


    def test_config_edits_survive_and_are_reported(self):
        self.write(".config/dotfiles-theme/config.toml", "[theme]\nname = 'dracula'\n")
        self.apply("nord")
        path = self.paths.user_config
        path.write_text(path.read_text() + "[icons]\ntheme = 'Later'\n")
        self.assertEqual(self.rollback()[1], [])
        self.assertEqual(path.read_text(), "[theme]\nname = \"dracula\"\n[icons]\ntheme = 'Later'\n")
        self.apply("nord")
        path.write_text("[theme]\nname = 'one-dark'\n")
        self.assertEqual(self.rollback()[1], [f"{path}: theme.name"])
        self.assertEqual(path.read_text(), "[theme]\nname = 'one-dark'\n")


class TomlEdit(unittest.TestCase):
    TEXT = "# top\n[a]\nx = 1 # one\ny = 'q # q'\n\n# about b\n[a.b]\nx = \"2\"\n"

    def test_only_the_value_changes(self):
        for table, key, value, old, new in (("a", "x", 5, "x = 1 #", "x = 5 #"),
                                            ("a", "y", "z", "'q # q'", '"z"'),
                                            ("a.b", "x", "é", '"2"', '"é"')):
            with self.subTest(f"{table}.{key}"):
                changed = tomledit.put(self.TEXT, table, key, value)
                self.assertEqual(changed, self.TEXT.replace(old, new))
                self.assertEqual(tomledit.get(changed, table, key), value)

    def test_adding_and_dropping_is_exact(self):
        for table, key in (("a", "new"), ("a.b", "new"), ("c", "x")):
            changed = tomledit.put(self.TEXT, table, key, 7)
            self.assertEqual(tomledit.get(changed, table, key), 7)
            self.assertEqual(tomledit.drop(changed, table, key), self.TEXT)
        self.assertLess(tomledit.put(self.TEXT, "a", "new", 7).index("new"), self.TEXT.index("# about"))

    def test_layouts_it_does_not_understand_are_refused(self):
        for text in ("a = { x = 1 }\n", "a.x = 1\n", '[a]\nx = """1\n2"""\n', "[a]\nx = [1,\n2]\n"):
            with self.subTest(text), self.assertRaises(ConfigError):
                tomledit.put(text, "a", "x", 3)


class Ini(unittest.TestCase):
    def test_repeated_keys_and_sections_use_the_last_one(self):
        text = "[A]\nk=1\nk=2\n[B]\nk=9\n[A]\nk=3\n"
        self.assertEqual(ini.get(text, "A", "k"), "3")
        self.assertEqual(ini.put(text, "A", "k", "4"), text.replace("k=3", "k=4"))

    def test_comments_spacing_and_line_endings_are_kept(self):
        text = "; note\r\n[A]\r\n#k=0\r\nk = 1\r\n"
        self.assertEqual(ini.put(text, "A", "k", "2"), text.replace("k = 1", "k =2"))


class JsonEdit(unittest.TestCase):
    TEXT = '{\n  // "a": 0,\n  "a": "x, }", // note\n  "n": {"a": [1, {"b": 2}]},\n  "z": 1\n}\n'

    def test_only_the_outermost_value_changes(self):
        self.assertEqual(jsonedit.get(self.TEXT, "", "a"), '"x, }"')
        self.assertEqual(jsonedit.put(self.TEXT, "", "a", '"y"'), self.TEXT.replace('"x, }"', '"y"'))
        self.assertIsNone(jsonedit.get(self.TEXT, "", "b"))

    def test_adding_and_dropping_is_exact(self):
        for text in (self.TEXT, '{"a": 1}', '{"a": 1, "b": 2}', '{\n\t"a": 1,\n}', '{\n}\n', "{ // note\n  \"a\": 1\n}"):
            with self.subTest(text):
                added = jsonedit.put(text, "", "new", '"v"')
                self.assertEqual(jsonedit.get(added, "", "new"), '"v"')
                self.assertEqual(jsonedit.drop(added, "", "new"), text)

    def test_any_entry_can_be_dropped(self):
        for text in ('{"a": 1, "b": 2, "c": 3}', '{\n  "a": 1,\n  "b": 2,\n  "c": 3\n}\n'):
            for key in "abc":
                left = json.loads(jsonedit.drop(text, "", key))
                self.assertEqual(sorted({"a", "b", "c"} - set(left)), [key])

    def test_broken_files_are_refused(self):
        for text in ("[]", '{"a": 1', '{"a" 1}', '{"a": }', '{"a": 1} x', '{"a": "'):
            with self.subTest(text), self.assertRaises(ConfigError):
                jsonedit.put(text, "", "a", "2")


class CssEdit(unittest.TestCase):
    def test_import_comes_first_and_can_be_removed(self):
        for text in ("", "/* @import url(\"c.css\"); */\na {}\n", '@charset "UTF-8";\na {}\n'):
            added = cssedit.put(text, "", "c.css", cssedit.PRESENT)
            self.assertLess(added.index("@import url"), len(added.partition("a {}")[0]) + 1)
            self.assertEqual(cssedit.get(added, "", "c.css"), cssedit.PRESENT)
            self.assertEqual(cssedit.drop(added, "", "c.css"), text)

    def test_an_import_of_the_user_is_recognised(self):
        for line in ("@import 'c.css';", '@import url("c.css");', '  @import url( "c.css" ) ;'):
            self.assertEqual(cssedit.put(line, "", "c.css", cssedit.PRESENT), line)


class Interrupted(Sandbox):
    def kill_at(self, step):
        script = Path(__file__).with_name("killed_apply.py")
        result = subprocess.run([sys.executable, str(script), str(self.tmp), step],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, -signal.SIGKILL, result.stderr)

    def recover(self):
        transactions = self.transactions()
        with transactions.lock():
            return transactions.recover()

    def test_killed_apply_is_undone_by_the_next_command(self):
        for step in ("links", "select", "ini", "gsettings", "config"):
            for earlier in (None, "nord"):
                with self.subTest(step=step, earlier=earlier), \
                        tempfile.TemporaryDirectory() as tmp:
                    self.tmp = Path(tmp).resolve()
                    self.make(self.tmp)
                    if earlier:
                        self.apply(earlier)
                    self.system.gsettings_set("", "icon-theme", "'x'")
                    before = self.state()
                    self.kill_at(step)
                    self.assertIn("interrupted", self.recover()[0])
                    self.assertEqual(before, self.state())
                    self.assertTrue(self.apply("dracula")[0])

    def test_killed_rollback_is_finished_by_the_next_command(self):
        before = self.state()
        self.apply()
        self.kill_at("rollback")
        self.recover()
        self.assertEqual(before, self.state())


if __name__ == "__main__":
    unittest.main()
