"""Command line interface."""
import argparse
import difflib
import os
import re
import signal
import sys

from . import config, wallpaper
from .adapter import load_adapters
from .errors import ConfigError, ThemeError
from .fsutil import write_atomic
from .paths import Paths
from .plan import build, plan_config
from .render import JinjaRenderer
from .store import Store
from .system import System
from .transaction import Transactions

SETTABLE = {
    "icons": ("icons", "theme"), "cursor": ("cursor", "theme"), "cursor.size": ("cursor", "size"),
    "accent": ("roles", "accent"), **{f"font.{key}": ("fonts", key) for key in config.FONT_KEYS},
}
BLOCKED = "not installed; choose another or install it first"


def active_theme(paths):
    store = Store(paths)
    return store.manifest(store.current_id() or "").get("theme", {}).get("id")


def chosen_theme(paths):
    """The theme config.toml asks for. If it names none, the active one, then the default."""
    named = config.load_user_settings(paths).get("theme", {}).get("name")
    return named or active_theme(paths) or config.load_defaults(paths)["theme"]["name"]


def load(paths, name=None, changes=()):
    settings = config.load_settings(paths, changes)
    preset = config.load_preset(paths, name or chosen_theme(paths))
    return settings, config.resolve(preset, settings)


def not_installed(paths, system, context):
    """(value, message) for fonts, icons and cursors this system does not have."""
    for family in sorted({font["family"] for font in context["fonts"].values()}):
        actual = system.font_family(family)
        if actual is not None and family not in actual.split(","):
            yield family, f"font {family!r} is {BLOCKED} ({actual!r} would be used)"
    for kind, name, part in (("icon", context["icons"]["name"], "index.theme"),
                             ("cursor", context["cursor"]["name"], "cursors")):
        roots = (paths.data / "icons", paths.home / ".icons", "/usr/share/icons")
        if not any(os.path.exists(os.path.join(root, name, part)) for root in roots):
            yield name, f"{kind} theme {name!r} is {BLOCKED}"


def make_plan(paths, system, name=None, changes=()):
    name = reference(name) if name else chosen_theme(paths)
    settings, context = load(paths, name, changes)
    plan = build(paths, load_adapters(paths.source / "adapters"), settings, context,
                 JinjaRenderer(), system, Transactions(paths, system).wanted())
    defaults = config.load_defaults(paths)
    shipped = {value for table in ("fonts", "icons", "cursor") for value in defaults[table].values()}
    warnings = config.contrast_warnings(context)
    for value, message in not_installed(paths, system, context):
        # A fresh system may lack a default; a value somebody chose must exist.
        (warnings if value in shipped else plan.problems).append(message)
    plan.config = plan_config(paths, defaults, [("theme", "name", name), *changes])
    return plan, warnings


def reference(name):
    """What to store in config.toml for a theme given on the command line."""
    if "/" in name or name.endswith((".conf", ".toml")):
        return os.path.abspath(os.path.expanduser(name))
    return name


def cmd_list(paths, system, args):
    for name, path in config.preset_files(paths).items():
        try:
            preset = config.load_preset(paths, name)
        except ConfigError as error:
            print(f"warning: {error}", file=sys.stderr)
            continue
        origin = "" if path.is_relative_to(paths.source) else "  (generated)"
        print(f"{name:24} {preset.variant:6}{origin}".rstrip())


def cmd_current(paths, system, args):
    store = Store(paths)
    generation = store.current_id()
    if generation is None:
        print("no theme has been applied by this system")
        return
    theme = store.manifest(generation).get("theme", {})
    print(f"{theme.get('id', 'unknown')} ({theme.get('variant', '?')}), generation {generation}")
    if args.verbose:
        _, context = load(paths)
        fonts = context["fonts"]
        print(f"config  {paths.user_config}\ntheme   {context['theme']['id']}\n"
              f"fonts   {fonts['ui']['family']} {fonts['ui']['size']}, "
              f"monospace {fonts['mono']['family']} {fonts['mono']['size']}\n"
              f"icons   {context['icons']['name']}\n"
              f"cursor  {context['cursor']['name']} {context['cursor']['size']}")


def show(plan):
    print(f"theme {plan.theme['id']} ({plan.theme['variant']}), generation {plan.generation}")
    print("\nfiles:")
    for name in sorted(plan.files):
        print(f"  {name}")
    changes = [f"link       {path} -> {new}" for path, old, new in plan.links if old != new]
    changes += [f"ini        {file} [{section}] {key}: {old} -> {new}"
                for file, section, key, old, new in plan.ini if old != new]
    changes += [f"gsettings  {key}: {old} -> {new}"
                for _, key, old, new in plan.gsettings if old != new]
    changes += [f"config     {table}.{key}: {old} -> {new}"
                for table, key, old, new in plan.config.get("edits", []) if old != new]
    changes += [f"reload     {' '.join(command)}" for command, *_ in plan.reloads]
    for title, items in (("changes", changes), ("skipped", plan.skipped),
                         ("problems that would block applying", plan.problems)):
        if items:
            print(f"\n{title}:")
            for item in items:
                print(f"  {item}")


def warn(messages):
    for message in messages:
        print(f"warning: {message}", file=sys.stderr)


def execute(paths, system, name=None, changes=()):
    """Plan and apply under the lock, then say what happened."""
    transactions = Transactions(paths, system)
    with transactions.lock():
        for message in transactions.recover():
            print(message, file=sys.stderr)
        plan, warnings = make_plan(paths, system, name, changes)
        changed, reload_warnings = transactions.apply(plan)
    warn(warnings + reload_warnings)
    print(f"{'applied' if changed else 'already active:'} {plan.theme['id']} ({plan.generation})")
    if changed and plan.restart:
        print(f"Restart to see the change: {', '.join(dict.fromkeys(plan.restart))}.")


def cmd_apply(paths, system, args):
    if args.dry_run:
        plan, warnings = make_plan(paths, system, args.theme)
        show(plan)
        warn(warnings)
        return
    execute(paths, system, args.theme)


def cmd_diff(paths, system, args):
    plan, _ = make_plan(paths, system, args.theme)
    store = Store(paths)
    generation = store.current_id()
    before = store.read(generation) if generation else {}
    for name in sorted(set(before) | set(plan.files)):
        sys.stdout.writelines(difflib.unified_diff(
            before.get(name, "").splitlines(True), plan.files.get(name, "").splitlines(True),
            f"current/{name}", f"{plan.theme['id']}/{name}"))


def cmd_rollback(paths, system, args):
    transactions = Transactions(paths, system)
    with transactions.lock():
        recovered = transactions.recover()
        if recovered:  # the interrupted change was the latest one, and is now undone
            print("\n".join(recovered))
            return
        history = transactions.history()
        if history and history[-1]["current"][0] is None and not args.to_none:
            raise ThemeError(
                "there is no earlier theme to go back to. 'rollback --to-none' removes this one,\n"
                "but applications that include its files, such as bars, may then fail to start.")
        active, kept, warnings = transactions.rollback()
    print(f"rolled back; active theme: {active or 'none'}")
    for item in kept:
        print(f"kept your change: {item}")
    warn(warnings)


def cmd_history(paths, system, args):
    for journal in Transactions(paths, system).history():
        print(f"{journal['theme']['id']:24} {journal['current'][1]}  {journal['state']}")


def cmd_generate(paths, system, args):
    if not config.NAME.fullmatch(args.name):
        raise ConfigError(f"invalid theme name {args.name!r}")
    if args.name in config.preset_files(paths) and not args.dry_run:
        if (paths.source / "presets" / f"{args.name}.toml").exists():
            raise ConfigError(f"{args.name!r} is a bundled theme; choose another name")
        if not args.force:
            raise ConfigError(f"theme {args.name!r} exists; use --force to replace it")
    data = wallpaper.generate(args.image, args.name, args.scheme, variant=args.variant)
    text = config.dump_toml(data)
    preset = config.Preset.parse(args.name, data, "generated palette")
    warn(config.contrast_warnings(config.resolve(preset, config.load_settings(paths))))
    if args.dry_run:
        print(text, end="")
        return
    target = paths.user_presets / f"{args.name}.toml"
    write_atomic(target, text)
    print(f"saved {target}")


def cmd_set(paths, system, args):
    table, key = SETTABLE[args.key]
    value = args.value
    if key.endswith("size"):
        try:
            value = int(value)
        except ValueError:
            raise ConfigError(f"{args.key}: expected a whole number") from None
    if args.key == "icons":
        settings, context = load(paths)
        if context["theme"]["variant"] == "light" and "light_theme" in settings["icons"]:
            key = "light_theme"  # the one in use now
    execute(paths, system, changes=[(table, key, value)])
    print(f"{table}.{key} = {value}")


def launchers_setting(paths, name):
    """The user's own launchers that start a program with this variable."""
    for path in sorted((paths.data / "applications").glob("*.desktop")):
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if re.search(rf"^Exec=(?:.*[\s\"'])?{re.escape(name)}=", text, re.M):
            yield path


def cmd_check(paths, system, args):
    """Report what is missing or conflicting. Changes nothing."""
    problems, notes = [], []
    settings, context = load(paths, args.theme)
    adapters = load_adapters(paths.source / "adapters")
    try:
        problems += build(paths, adapters, settings, context, JinjaRenderer(), system,
                          Transactions(paths, system).wanted()).problems
    except ThemeError as error:
        problems.append(str(error))
    if not system.which("matugen"):
        notes.append("matugen is not installed; only 'generate' needs it (package matugen)")
    names = system.session_environment()
    problems += [f"{item['name']} is set: {item['reason']}"
                 for adapter in adapters for item in adapter.conflicts_env if item["name"] in names]
    problems += [f"{path} sets {item['name']}: {item['reason']}" for adapter in adapters
                 for item in adapter.conflicts_env for path in launchers_setting(paths, item["name"])]
    problems += [message for _, message in not_installed(paths, system, context)]
    notes += config.contrast_warnings(context)
    print("\n".join(dict.fromkeys(problems)) or "no problems found")
    for note in notes:
        print(f"note: {note}")
    return 1 if problems else 0


def parser():
    main = argparse.ArgumentParser(prog="sys-theme", description="Appearance of the whole desktop.")
    main.add_argument("--home", metavar="DIR", help="work in DIR instead of the real desktop")
    commands = main.add_subparsers(dest="command", required=True)

    def add(name, function, text):
        command = commands.add_parser(name, help=text, description=text)
        command.set_defaults(function=function)
        return command

    add("list", cmd_list, "list themes")
    current = add("current", cmd_current, "show the active theme")
    current.add_argument("-v", "--verbose", action="store_true", help="also show fonts, icons and cursor")
    add("history", cmd_history, "show applied themes that can be rolled back")
    apply = add("apply", cmd_apply, "apply a theme")
    apply.add_argument("--dry-run", action="store_true", help="show the changes only")
    rollback = add("rollback", cmd_rollback, "undo the latest apply")
    rollback.add_argument("--to-none", action="store_true", help="also undo the very first apply")
    check = add("check", cmd_check, "report missing dependencies and conflicts")
    diff = add("diff", cmd_diff, "compare a theme with the active one")
    for command in (apply, check, diff):
        command.add_argument("theme", nargs="?", help="name or path (default: the one in config.toml)")
    generate = add("generate", cmd_generate, "create a theme from an image")
    generate.add_argument("image")
    generate.add_argument("--name", required=True)
    generate.add_argument("--scheme", default="scheme-tonal-spot")
    generate.add_argument("--variant", choices=config.VARIANTS, default="dark")
    generate.add_argument("--dry-run", action="store_true", help="print the theme only")
    generate.add_argument("--force", action="store_true", help="replace a generated theme")
    change = add("set", cmd_set, "change one setting in config.toml and apply it")
    change.add_argument("key", choices=sorted(SETTABLE))
    change.add_argument("value")
    return main


def terminate(signum, frame):
    raise SystemExit(128 + signum)  # lets an apply undo itself


def main(argv=None):
    args = parser().parse_args(argv)
    signal.signal(signal.SIGTERM, terminate)
    signal.signal(signal.SIGHUP, terminate)
    try:
        paths = Paths.detect(args.home)
        return args.function(paths, System(paths), args) or 0
    except (ThemeError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
