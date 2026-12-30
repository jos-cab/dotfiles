import json
import shutil
import unittest

from support import DEMO, Sandbox

from engine.adapter import load_adapters
from engine.config import load_settings, merge
from engine.errors import ConfigError, ConflictError, RenderError, ThemeError


class Generation(Sandbox):
    def test_same_input_gives_the_same_generation(self):
        first, second = self.plan(), self.plan()
        self.assertEqual((first.generation, first.files), (second.generation, second.files))
        self.assertNotEqual(first.generation, self.plan("dracula").generation)

    def test_planning_writes_nothing(self):
        before = self.state()
        self.plan()
        self.assertEqual(before, self.state())
        self.assertFalse(self.paths.state.exists())

    def test_reapplying_changes_nothing(self):
        self.assertTrue(self.apply()[0])
        before = self.state()
        self.assertFalse(self.apply()[0])
        self.assertEqual(before, self.state())
        self.assertEqual(len(self.transactions().journals()), 1)

    def test_hand_edited_generation_is_set_aside_and_rebuilt(self):
        self.apply()
        generation = self.transactions().store.current_id()
        file = self.paths.generations / generation / "demo/colors.conf"
        original = file.read_text()
        file.write_text("edited")
        self.apply("dracula")
        self.apply("nord")
        self.assertEqual(file.read_text(), original)
        aside = self.paths.generations / f"{generation}.modified-1/demo/colors.conf"
        self.assertEqual(aside.read_text(), "edited")

    def test_template_error_changes_nothing(self):
        self.apply()
        before = self.state()
        self.adapter("demo", DEMO, {"colors.j2": "{{ role.acent }}"})
        with self.assertRaisesRegex(RenderError, "demo: colors.j2: role.acent"):
            self.apply("dracula")
        self.assertEqual(before, self.state())


    def test_damaged_or_deleted_generation_is_repaired_on_reapply(self):
        self.apply()
        file = self.paths.current / "demo/colors.conf"
        original, before = file.read_text(), self.state()
        file.write_text("damaged")
        self.assertTrue(self.apply()[0])
        self.assertEqual(file.read_text(), original)
        shutil.rmtree(self.paths.generations)
        self.assertTrue(self.apply()[0])
        self.assertEqual((file.read_text(), self.state()), (original, before))
        self.assertEqual(len(self.transactions().journals()), 1)

    def test_file_that_is_not_utf8_is_reported_and_left_alone(self):
        path = self.paths.config / "demo/app.conf"
        path.write_bytes(b"[Look]\nx=\xe9\n")
        with self.assertRaisesRegex(ThemeError, "not valid UTF-8"):
            self.apply()
        self.assertEqual(path.read_bytes(), b"[Look]\nx=\xe9\n")

    def test_symlinks_cannot_lead_out_of_a_separate_home(self):
        outside = self.tmp / "outside"
        (self.paths.config / "demo").rename(outside)
        (self.paths.config / "demo").symlink_to(outside)
        with self.assertRaisesRegex(ConflictError, "outside --home"):
            self.apply()
        self.assertEqual(sorted(p.name for p in outside.iterdir()), ["app.conf", "settings.json", "user.css"])


class Adapters(Sandbox):
    SMALL = ('schema = 1\ndescription = "x"\n[[render]]\ntemplate = "a.j2"\noutput = "a"\n'
             '[[link]]\npath = "extra/a"\nto = "a"\n')

    def test_a_new_directory_is_all_a_new_application_needs(self):
        self.adapter("extra", self.SMALL, {"a.j2": "{{ role.accent | shout }}"})
        (self.source / "adapters/extra/plugin.py").write_text(
            "FILTERS = {'shout': lambda value: value.upper() + '!'}\n")
        self.apply()
        self.assertEqual((self.paths.config / "extra/a").read_text(), "#B792B0!")

    def test_plugin_filters_are_private_to_their_adapter(self):
        self.adapter("extra", self.SMALL, {"a.j2": "x"})
        (self.source / "adapters/extra/plugin.py").write_text("FILTERS = {'shout': str}\n")
        filters = {a.name: a.filters for a in load_adapters(self.source / "adapters")}
        self.assertEqual((filters["demo"], list(filters["extra"])), ({}, ["shout"]))

    def test_rejects_invalid_manifests(self):
        for label, manifest in {
            "unknown key": 'wrong = 1\n' + self.SMALL,
            "escaping output": self.SMALL.replace('output = "a"', 'output = "../a"'),
            "missing template": self.SMALL.replace("a.j2", "b.j2"),
            "link to nothing": self.SMALL.replace('to = "a"', 'to = "b"'),
            "bad root": self.SMALL + 'root = "etc"\n',
            "number as path": self.SMALL.replace('path = "extra/a"', "path = 5"),
            "enabled as text": 'enabled = "no"\n' + self.SMALL,
            "options as text": 'options = "x"\n' + self.SMALL,
            "command as text": self.SMALL + '[[reload]]\ncommand = "x"\n',
            "exit codes as text": self.SMALL + '[[reload]]\ncommand = ["x"]\nok_codes = ["0"]\n',
            "JSON under another name": self.SMALL + '[[json]]\nfile = "a.conf"\n[json.set]\na = "1"\n',
            "JSON as INI": self.SMALL + '[[ini]]\nfile = "a.json"\n[ini.set.A]\na = "1"\n',
            "import leaving its directory": self.SMALL + '[[css_import]]\nfile = "a.css"\nname = "../b.css"\n',
            "numeric gsettings": self.SMALL + '[[gsettings]]\nschema = "a"\nkey = "b"\nvalue = 1\n',
        }.items():
            with self.subTest(label), self.assertRaises(ConfigError):
                self.adapter("extra", manifest, {"a.j2": "x"})
                load_adapters(self.source / "adapters")

    def test_json_values_must_be_json(self):
        self.adapter("extra", self.SMALL + '[[json]]\nfile = "a.json"\n[json.set]\na = "{{ theme.id }}"\n',
                     {"a.j2": "x"})
        with self.assertRaisesRegex(ConfigError, "not a JSON value"):
            self.plan()

    def test_file_that_cannot_be_edited_blocks_and_is_left_alone(self):
        broken = self.write(".config/demo/settings.json", '{"look.theme": ')
        self.assertIn("cannot edit", " ".join(self.plan().problems))
        self.assertEqual(broken.read_text(), '{"look.theme": ')

    def test_factory_protects_what_the_user_chose(self):
        manifest = self.SMALL + (
            '[[gsettings]]\nschema = "a"\nkey = "slot"\ntype = "numbers"\n'
            'factory = "(0.0, 1.0)"\nvalue = "(0.597, 1.0)"\n'
            '[[gsettings]]\nschema = "a"\nkey = "pens"\nmerge = true\n'
            """factory = '{"ink": {"r": 0, "a": 1}, "text": {"r": 0, "a": 1}}'\n"""
            """value = '{"ink": {"r": 9, "a": 1}, "text": {"r": 9, "a": 1}}'\n""")
        slots = {"nord": "(0.597, 1.0)", "dracula": "(0.3, 1.0)"}

        def apply(theme):
            self.adapter("demo", manifest.replace(slots["nord"], slots[theme]), {"a.j2": "{{ role.accent }}"})
            self.apply(theme)
        get, put = (lambda key: self.system.gsettings_get("a", key)), (lambda k, v: self.system.gsettings_set("a", k, v))
        # Untouched: replaced, by later themes too, and rolled back although floats print differently.
        put("slot", "(0.0, 1.0)")
        put("pens", """'{"ink":{"r":0.0,"a":1.0},"text":{"r":0.0,"a":0.5},"width":2}'""")
        apply("nord")
        self.assertIn('"ink":{"r":9,"a":1},"text":{"r":0.0,"a":0.5},"width":2', get("pens"))
        put("slot", "(0.59699999999999998, 1.0)")
        put("pens", get("pens").replace('"width":2', '"width":7'))  # the application saved
        apply("dracula")
        self.assertEqual(get("slot"), "(0.3, 1.0)")
        _, kept = self.rollback()
        self.assertEqual((get("slot"), kept), ("(0.59699999999999998, 1.0)", []))
        # Chosen by the user: kept by every later theme.
        put("slot", "(0.8, 1.0)")
        for theme in ("dracula", "nord", "dracula"):
            apply(theme)
            self.assertEqual(get("slot"), "(0.8, 1.0)")
        for _ in range(4):
            self.rollback()
        self.assertEqual(get("slot"), "(0.8, 1.0)")
        self.assertIn('"ink":{"r":0.0,"a":1.0},"text":{"r":0.0,"a":0.5},"width":7', get("pens"))

    def test_factory_on_a_new_installation(self):
        """Rnote before its first start: nothing stored, so the colours must be put there."""
        pens = '{"pens": {"ink": {"r": %s, "a": 1.0}}}'
        self.adapter("demo", self.SMALL + '[[gsettings]]\nschema = "a"\nkey = "pens"\nmerge = true\n'
                     + f"factory = '{pens % 0.0}'\nvalue = '{pens % 0.847}'\n", {"a.j2": "x"})
        self.system.gsettings_set("a", "pens", "''")
        self.apply("nord")
        self.assertEqual(self.system.gsettings_get("a", "pens"), """'{"pens":{"ink":{"r":0.847,"a":1.0}}}'""")
        # The first start fills in the rest, and loses digits. Undoing leaves only what is not ours.
        self.system.gsettings_set("a", "pens", """'{"pens":{"ink":{"r":0.84700000286,"a":1.0},"width":2},"dpi":96}'""")
        transactions = self.transactions()
        with transactions.lock():
            _, kept, _ = transactions.rollback()
        self.assertEqual((self.system.gsettings_get("a", "pens"), kept),
                         ("""'{"pens":{"width":2},"dpi":96}'""", []))

    def test_json_inside_gsettings_is_changed_only_where_asked(self):
        manifest = self.SMALL + ('[[gsettings]]\nschema = "a"\nkey = "preset"\nmerge = true\n'
                                 'value = \'{"page": {"color": "{{ theme.id }}"}}\'\n')
        self.adapter("extra", manifest, {"a.j2": "x"})
        self.system.gsettings_set("a", "preset", """'{"size":1.0,"page":{"color":"x","grid":[1,2]}}'""")
        self.assertIn(["a", "preset", """'{"size":1.0,"page":{"color":"x","grid":[1,2]}}'""",
                       """'{"size":1.0,"page":{"color":"nord","grid":[1,2]}}'"""], self.plan().gsettings)
        self.system.gsettings_set("a", "preset", "'text'")
        with self.assertRaisesRegex(ConfigError, "cannot merge"):
            self.plan()

    def test_an_application_can_be_detected_by_its_files(self):
        self.adapter("extra", 'detect = "~/.app/config"\n' + self.SMALL, {"a.j2": "x"})
        self.assertIn("extra: ~/.app/config does not exist", self.plan().skipped)
        self.write(".app/config", "")
        self.assertNotIn("extra", " ".join(self.plan().skipped))

    def test_broken_plugin_is_reported(self):
        self.adapter("extra", self.SMALL, {"a.j2": "x"})
        (self.source / "adapters/extra/plugin.py").write_text("1 / 0\n")
        with self.assertRaisesRegex(ConfigError, "plugin.py failed"):
            load_adapters(self.source / "adapters")

    def test_link_path_cannot_escape_its_root(self):
        self.adapter("extra", self.SMALL.replace("extra/a", "../../a"), {"a.j2": "x"})
        with self.assertRaises(ConfigError):
            self.plan()

    def test_two_adapters_cannot_own_one_target(self):
        self.adapter("extra", self.SMALL.replace("extra/a", "demo/theme.conf"), {"a.j2": "x"})
        with self.assertRaisesRegex(ConfigError, "same target"):
            self.plan()

    def test_missing_requirement_names_the_package_and_blocks(self):
        self.adapter("extra", self.SMALL + '[[requires]]\ncommand = "nope"\npackage = "nope-pkg"\n',
                     {"a.j2": "x"})
        before = self.state()
        with self.assertRaisesRegex(ConflictError, "nope-pkg"):
            self.apply()
        self.assertEqual(before, self.state())

    def test_absent_and_disabled_adapters_are_skipped(self):
        self.adapter("extra", 'detect = "nope"\n' + self.SMALL, {"a.j2": "x"})
        self.assertNotIn("extra/a", self.plan().files)
        settings = merge(load_settings(self.paths), {"adapters": {"demo": {"enabled": False}}})
        self.assertNotIn("demo/colors.conf", self.plan(settings=settings).files)

    def test_options_are_checked(self):
        for options in ({"stile": "x"}, {"style": 1}):
            settings = merge(load_settings(self.paths), {"adapters": {"demo": {"options": options}}})
            with self.subTest(options), self.assertRaises(ConfigError):
                self.plan(settings=settings)

    def test_foreign_file_and_foreign_link_are_never_replaced(self):
        path = self.write(".config/demo/theme.conf", "mine")
        before = self.state()
        with self.assertRaisesRegex(ConflictError, "not managed"):
            self.apply()
        self.assertEqual(before, self.state())
        path.unlink()
        path.symlink_to("/somewhere/else")
        with self.assertRaisesRegex(ConflictError, "not managed"):
            self.apply()

    def test_link_to_a_file_this_repository_no_longer_has_is_taken_over(self):
        from support import REPO
        path = self.paths.config / "demo/theme.conf"
        path.symlink_to(REPO / "demo/was-here-before")
        self.apply()
        self.assertIn("accent=", path.read_text())
        self.rollback()
        self.assertEqual(path.readlink(), REPO / "demo/was-here-before")

    def test_ini_file_linked_into_the_repository_is_refused(self):
        from support import REPO
        path = self.paths.config / "demo/app.conf"
        path.unlink()
        path.symlink_to(REPO / "mako/config")
        with self.assertRaisesRegex(ConflictError, "repository"):
            self.apply()

    def test_manifest_records_the_theme(self):
        manifest = json.loads(self.plan().files["manifest.json"])
        self.assertEqual((manifest["theme"]["id"], manifest["adapters"]), ("nord", ["demo"]))


if __name__ == "__main__":
    unittest.main()
