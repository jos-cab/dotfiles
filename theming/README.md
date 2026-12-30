# Theming system

One command that generates colours, fonts, icons and cursors for the whole
desktop from a single theme, and can undo what it did.

`sys-theme` is the only command. `dotfiles-theme NAME` still works and runs
`sys-theme apply NAME`.

## Dependencies

| Arch package | Needed for |
| --- | --- |
| `python` 3.11 or newer | everything |
| `python-jinja` | `apply`, `diff`, `check` |
| `adw-gtk-theme` | the `gtk3` and `gtk4` adapters |
| `qt5ct`, `qt6ct` | the `qt5` and `qt6` adapters |
| `matugen` 4 | `generate` only |
| `ttf-jetbrains-mono-nerd`, `papirus-icon-theme`, `qogir-cursor-theme-git` (AUR) | the default font, icons and cursor |

Everything except `generate` works without Matugen. A missing package is
reported by name before anything is written.

The tests also use `g++`, `pkg-config`, the Qt headers, `python-gobject`, `kitty`
and `luac` where present.

## Commands

```bash
sys-theme list
sys-theme current [-v]              # -v adds fonts, icons and cursor
sys-theme apply [THEME]             # a name from `list`, or a file
sys-theme apply [THEME] --dry-run   # preview, changes nothing
sys-theme set KEY VALUE             # change one setting and apply it
sys-theme rollback                  # undo the latest apply or set
sys-theme history
sys-theme check [THEME]             # missing packages, conflicts, contrast
sys-theme diff [THEME]              # compare generated files with the active ones
sys-theme generate IMAGE --name NAME [--variant light] [--dry-run] [--force]
```

`set` keys: `icons`, `cursor`, `cursor.size`, `accent`, `font.family`,
`font.ui_size`, `font.monospace_size`, and the optional `font.ui_family`,
`font.document_family`, `font.document_size` and `font.monospace_family`.
`set icons` changes the icons in use now: `light_theme` under a light theme,
`theme` otherwise.

- `apply NAME` and `set` change `config.toml` and apply it as one step. If
  anything fails, the file and the desktop stay as they were.
- `apply` without a name applies `config.toml`. Run it after editing the file.
- `set` changes one value and keeps comments, order and every other value.
- `rollback` also puts back the values it had changed in `config.toml`.
- A font, icon theme or cursor that is not installed is refused. A missing
  *default* is only a warning, so a new system can still get a theme.

`check` exits with 1 if something would block or break a theme. Lines starting
with `note:` are only information.

`--home DIR` goes before the command and works in a separate directory. It
ignores `XDG_*`, does not use the session bus, never runs reload commands, and
refuses to follow symlinks that lead out of `DIR`.

`rollback` refuses to remove the only theme left, because Waybar and Mako cannot
start without one. `rollback --to-none` does it anyway.

## Layout

```
theming/
  sys-theme           entry point
  settings.toml       defaults for every machine
  presets/            one palette per file
  adapters/<name>/    one application or toolkit per directory
  engine/             the core; knows no application by name
tests/theme/

~/.local/state/dotfiles-theme/
  generations/<id>/   generated files, named after a hash of their content
  current             symlink to the active generation
  journals/           what each apply changed, for rollback
~/.local/share/dotfiles-theme/palettes/   themes made by `generate`
~/.config/dotfiles-theme/config.toml      your settings: the file to edit
```

## Architecture

```
preset + settings -> resolve -> plan -> commit generation -> apply -> reload
```

1. **Resolve.** Palette, roles, fonts, icons and cursor become plain data.
2. **Plan.** Every template is rendered in memory and every change is listed.
   Invalid settings, template mistakes, missing packages and files the engine
   does not own all stop here, before anything is written.
3. **Commit.** Files go to a directory named after their content. The same input
   always gives the same directory.
4. **Apply.** A journal with old and new values is written first. Then links,
   the `current` symlink, INI keys and gsettings are changed.
5. **Reload.** Running applications are told. Failures here are only warnings.
   Applying the theme in use again changes nothing but tells them again.

### Rollback

- `rollback` undoes the latest apply. It can be repeated.
- If an apply fails, its changes are undone immediately.
- If it is killed, the next `apply` or `rollback` undoes it first.
- A value is only restored if it is still the one the engine wrote. Your later
  edits are kept and reported.
- Files and links the engine did not create are never replaced.
- Applications are reloaded after a rollback too. The live cursor is the
  exception when no theme is left: log in again to get the old one.
- If generated files were damaged or deleted, applying the theme again repairs
  them. An edited copy is kept as `<id>.modified-N`.

**This is not atomic across applications.** The files behind `current` switch
together, but links, INI files and gsettings change one after another, and each
application notices in its own time, or only after a restart.

## Configuration

### Presets

```toml
schema = 1
name = "Nord"
variant = "dark"          # or "light"

[palette]                 # all 24 keys, lowercase #rrggbb
base = "#2e3440"
# mantle crust surface0 surface1 surface2 text subtext0 subtext1 overlay0
# rosewater flamingo pink mauve red maroon peach yellow green teal sky
# sapphire blue lavender

[roles]                   # optional: a palette key or #rrggbb
accent = "blue"

[apps]                    # optional: free text for templates, as apps.<name>
```

The **palette** is the raw colours. **Roles** say what a colour is for, and are
what templates should use. Defaults:

| Role | Palette key | Role | Palette key |
| --- | --- | --- | --- |
| `background` | `base` | `accent` | `mauve` |
| `background_alt` | `mantle` | `on_accent` | `base` |
| `background_deep` | `crust` | `link`, `info` | `blue` |
| `surface`, `border` | `surface0` | `error` | `red` |
| `surface_hover` | `surface1` | `success` | `green` |
| `foreground` | `text` | `warning` | `yellow` |
| `foreground_dim` | `subtext0` | `on_error`, `on_success`, `on_warning` | `base` |
| `muted` | `overlay0` | `cursor` | `rosewater` |

Templates also have surface roles that are mixed from these for dark and light
separately, so that windows, bars, cards and controls can be told apart. A preset
or `config.toml` can set them too:

| Role | Use |
| --- | --- |
| `view`, `view_alt` | lists, text fields; alternate rows |
| `chrome` | header bars, sidebars, tool bars |
| `card`, `raised` | cards; menus and dialogs |
| `control` | buttons at rest |
| `tabstrip` | behind browser tabs; darker than the window, which is the open tab |
| `line`, `disabled`, `selection` | separators; unavailable text; selected text |

The distance of each surface from the background follows Adwaita, measured in L*
(see `SURFACE_STEPS` in `engine/config.py`). A palette's own colour is used when it
fits and moved to the nearest step when it does not. A role set in a preset or in
`config.toml` is used as it is.

Unknown or missing keys are errors. Low contrast is a warning.

#### Contrast

Every bundled preset reaches 4.5:1 (WCAG AA, normal text) for the combinations
in `CONTRAST_PAIRS` in `engine/config.py`, and the tests also measure the colours
in the generated GTK, Qt, Kitty and Zathura files. Another test checks that surfaces,
controls, selections and disabled text can be told apart. Five presets adjust some roles
for this and leave the palette as it was: `catppuccin-latte`, `gruvbox-dark`,
`nord`, `one-dark` and `solitary-massif`. Two things are not covered:

- `muted` is only for borders and disabled text. Use `foreground_dim` for text.
- Terminal colours 0 to 15 are the plain palette, as terminal themes expect.

Status colours on cards and dialogs use the `readable` filter, because `surface`
is lighter than the window.

### Settings

`~/.config/dotfiles-theme/config.toml` is the source of truth for your choices.
The first `apply` creates it. Every table and key is optional.

```toml
[theme]
name = "nord"             # a name from `sys-theme list`, or an absolute path

[fonts]
family = "JetBrainsMono Nerd Font"
ui_size = 10
monospace_size = 12
# ui_family, document_family, document_size and monospace_family override these

[icons]
theme = "Papirus-Dark"
light_theme = "Papirus-Light"   # used instead by light themes

[cursor]
theme = "Qogir-cursors"
size = 24

[roles]                   # optional, wins over the preset
accent = "blue"

[adapters.wofi]           # optional
enabled = false

[adapters.qt6.options]    # options the adapter declares
style = "Fusion"
```

Later layers win: `theming/settings.toml`, the preset (colours only), then
`config.toml`. If `config.toml` names no theme, the active one is kept.

There is no `variant` here. Dark or light is declared by each preset, so the two
can never disagree; `sys-theme current` shows it.

### Wallpaper themes

`generate` asks Matugen for Material colours and saves an ordinary preset, so
applying it later does not need Matugen. Surfaces, text, accent and error come
from Material. It has no green, yellow or blue, so those use fixed hues tinted
towards the primary colour. `--variant light` makes a light theme. Roles that
would fall short of 4.5:1 contrast are adjusted in lightness.

## Adding an application

Create `adapters/<name>/`. The engine does not need to change.

```toml
# adapters/foot/adapter.toml
schema = 1
description = "Foot terminal"
detect = "foot"                  # optional: skip if this program, or ~/path, is missing

[[render]]
template = "theme.ini.j2"
output = "theme.ini"

[[link]]
path = "foot/theme.ini"          # under ~/.config
to = "theme.ini"
```

```jinja
{# adapters/foot/theme.ini.j2 #}
font={{ fonts.mono.family }}:size={{ fonts.mono.size }}
[colors]
background={{ role.background | bare }}
```

Then include `theme.ini` from the application's own config.

| Table | Purpose |
| --- | --- |
| `restart` | Text: applications that only change after a restart. `apply` prints it |
| `[options]` | Defaults that `[adapters.<name>.options]` can change |
| `[[render]]` | `template`, `output` |
| `[[link]]` | `path`, `to`; `root` is `config` (default), `data` or `home`; `pin = "generation"` points at a fixed generation instead of `current` |
| `[[ini]]` | `file`, `root`, and `[ini.set.<section>]` keys to manage; `[ini.set.""]` is for keys before any section |
| `[[json]]` | `file`, `root`, and `[json.set]`: top-level keys and their JSON values. Comments and layout are kept |
| `[[css_import]]` | `file`, `root`, `name`: keeps one `@import url("name")` at the top of a CSS file that is yours |
| `[[gsettings]]` | `schema`, `key`, `value`; `type` is `string` (default), `int` or `numbers`, such as `(0.1, 1.0)`; `merge = true` adds a JSON object to the JSON object already in the key; `factory` is the original value, and then only that value, or one from the theme in use, is replaced |
| `[[reload]]` | `command` as a list, `ok_codes`, `timeout` in seconds (10); `apply_only = true` if it names a value of this theme, so it is not run once the theme is gone |
| `[[requires]]` | `path` or `command`, and the `package` that provides it |
| `[[conflicts_env]]` | A variable `check` should warn about, in the session or in a launcher of yours, and the `reason` |

Paths and values are templates too. Available: `theme.id`, `theme.name`,
`theme.variant`, `palette.*`, `role.*`, `fonts.{ui,document,mono}.{family,size}`,
`icons.name`, `cursor.{name,size}`, `apps.*`, `options.*` and
`paths.{current,config,data,adapter}`. Filters: `bare`, `rgb`, `argb`,
`mix(other, weight)` and `readable(background)`, which changes lightness only as
far as 4.5:1 needs. An optional `plugin.py` with a `FILTERS` dict adds filters
for that adapter only; it is ordinary Python and runs with your permissions.

**Kvantum** would be a new `kvantum` adapter that renders its theme and config,
plus `style = "kvantum"` in the options of `qt5` and `qt6`.

## Application notes

"Include" is the line the application's own config needs. This repository has all
of them. The one for libadwaita is added to `gtk-4.0/gtk.css` automatically.

| Adapter | Include | New colours in running apps |
| --- | --- | --- |
| `gtk3` | none | yes |
| `gtk4` | none | after a restart |
| `libadwaita` | added automatically | after a restart |
| `qt5`, `qt6` | none | yes |
| `kitty` | `include theme.conf` | on reload |
| `waybar` | `@import "theme.css";` | on reload |
| `mako` | `include=~/.config/mako/theme` | on reload |
| `zathura` | `include theme` | after a restart |
| `hyprland` | `pcall(require, "theme")` | on reload |
| `wofi`, `imv` | none, the whole file is generated | next launch |
| `kde`, `okular`, `easyeffects` | none | after a restart |
| `neovim` | `nvim/lua/plugins/colorscheme.lua` reads `theme.lua` | after a restart |
| `shell` | `zsh/environment.zsh` reads `theme.zsh` (highlighting, fzf) | new shells |
| `rnote` | none | dark or light at once, the rest after a restart |
| `btop` | none | after a restart |
| `brave` | none | yes; the first time with Brave closed, see below |
| `vscode` | none | yes |
| `betterdiscord` | none | yes, through BetterDiscord |
| `spicetify` | none | after a restart |

Brave, Chrome and other GTK-aware browsers follow the GTK theme when their own
appearance setting is "Use GTK".


### Limitations

- **GTK3** needs adw-gtk3. A running app only notices a new theme *name*, so
  changing the colours inside the active theme needs an app restart.
- **GTK3** and **GTK4** also load `gtk-3.0/gtk.css` and `gtk-4.0/gtk.css` from
  `~/.config`. Colours defined there override the generated ones.
- **GTK4** apps without libadwaita use the generated theme on top of adw-gtk3.
  They also load `gtk-4.0/gtk.css`, so the libadwaita colours apply to them too.
- **libadwaita** ignores GTK themes. Overriding its CSS variables works but is
  not a stable interface, and an update may break it.
- GTK4 and libadwaita follow dark or light through the desktop portal.
- **`GTK_THEME`** must not be set. It breaks all three GTK targets. `check` also looks for
  it in your own launchers, `~/.local/share/applications/*.desktop`: Wofi starts those
  instead of the ones of the system, so an application can look right from a terminal only.
- **Qt** uses Fusion. `QT_STYLE_OVERRIDE` would override it.
- **KDE applications** take their colours from a KDE colour scheme, which the `kde`
  adapter provides. A `ColorScheme` in an application's own settings wins. The
  `okular` and `easyeffects` adapters set that key; other KDE applications where
  you once chose a scheme need it changed in their menu.
- Applications that draw their own theme, such as **OBS**, are not changed.
- **Rnote:** only the preferences are changed: dark or light, the paper of new
  documents, and those pen and colour-picker colours that nobody has changed.
  Documents, and the paper colour stored in each of them, are never touched, so an
  old document can keep a paper of the other variant. Close Rnote before changing
  the theme: it stores its pens when it closes. On a new
  installation the pens get the colours of the theme before the first start.
- **Brave** and other Chromium browsers take the tab strip, the open tab and the menus
  from the GTK theme. Hovered tabs, the focus ring and links have the hue of the accent,
  but a saturation and lightness of Brave's own, which no theme can set. The `brave`
  adapter picks its quietest scale, once, for each profile that uses the GTK theme and
  has no other scale chosen; from then on the colours follow every theme by themselves.
  Brave rewrites that setting while it runs, so close it for that first `apply`.
  A rollback leaves the scale as it is.
- **VS Code** gets one small extension per theme, `dotfiles-theme-<id>`. They stay
  installed so that switching back is immediate; remove them from VS Code.
  `editor.tokenColorCustomizations` in your settings still wins.
- **Discord and Spotify** share one design, `adapters/app_design.py`: four planes from
  the back of the window to its menus, four strengths of text with a measured contrast,
  and signal colours that stay recognisable in a muted palette. The accent is only used
  for the main action and for what is active.
- **Discord:** the theme is local, nothing is loaded from the network. It rebuilds the
  colour ramps that all of Discord is made from, once for each of its modes, so a light
  theme also works while Discord's own appearance setting is dark. After the first
  `apply` that adds the theme, restart Discord once; later changes are live.
- **Spotify** must be patched by Spicetify, which every Spotify update undoes. The
  Spicetify task in the update menu (`Super + U`) does it again.
- **Cursor:** programs that read `XCURSOR_THEME` need a new login. Live switching
  uses `hyprctl setcursor`.
- **Flatpak** applications are not handled.
- Waybar and Mako do not start if the file they include is missing, so
  `install.sh` applies a theme before it links their configs.
- Rolling back a gsettings key that was never set stores its default value
  explicitly.
- Old generations are not removed automatically.
- A dock hidden with `Super + W` is shown again by a theme change: Waybar forgets
  that state when it reloads.
- Tray icons are drawn by their applications. A white one stays white on a light bar.

## Tests

```bash
python3 -m unittest discover -s tests/theme
```

They use temporary directories only. They render the real
templates and have Qt, GTK, Kitty and Lua read the result. Tests that need a
missing package are skipped and say which one.

`tests/visual/` has one gallery of widgets each for GTK3, GTK4, libadwaita, Qt5 and
Qt6, and `shoot.sh` takes screenshots of them. They need a compositor, so they are
for looking at after changing a toolkit template, not part of the tests:

```bash
WAYLAND_DISPLAY=... XDG_RUNTIME_DIR=... tests/visual/shoot.sh catppuccin-latte /tmp/shots
```
