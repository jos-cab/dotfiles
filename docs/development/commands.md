# Verified Commands

Executed from the repository root. Only commands with successful output are listed.

## Bash Syntax

```sh
bash -n install.sh theme \
  hyprland/scripts/capture-selection \
  hyprland/scripts/clipboard-history \
  hyprland/scripts/color-picker \
  hyprland/scripts/adjust_gaps \
  hyprland/scripts/update-packages \
  hyprland/scripts/system-update/system-update.sh \
  hyprland/scripts/system-update/lib/common.sh \
  hyprland/scripts/system-update/lib/checks.sh \
  hyprland/scripts/system-update/lib/updates.sh \
  hyprland/scripts/system-update/lib/apps.sh \
  hyprland/scripts/system-update/lib/cleanup.sh \
  hyprland/scripts/system-update/lib/menu.sh \
  waybar/scripts/media-popup-toggle \
  waybar/scripts/popup-toggle \
  waybar/scripts/power-menu.sh \
  waybar/scripts/power-confirm.sh \
  waybar/scripts/reboot-confirm.sh
```

Result: OK.

## Python Syntax

```sh
python3 -m py_compile waybar/scripts/media-popup waybar/scripts/media-status \
  waybar/scripts/calendar-popup
```

Result: OK.

## Lua Syntax

```sh
find hyprland nvim -type f -name '*.lua' -print0 | xargs -0 -r -n1 luac -p
```

Result: OK.

## Zsh Syntax

```sh
zsh -n zsh/zshrc zsh/zinit.zsh zsh/environment.zsh zsh/aliases.zsh \
   zsh/functions.zsh zsh/completions.zsh zsh/plugins.zsh zsh/integrations.zsh
```

Result: OK.

## Waybar JSONC

```sh
sed -E 's@//.*$@@; s@/\*([^*]|\*[^/])*\*/@@g' waybar/config.jsonc | jq empty
sed -E 's@//.*$@@; s@/\*([^*]|\*[^/])*\*/@@g' waybar/dock.jsonc | jq empty
```

Result: OK.

## Waybar Popups

```sh
python3 tests/waybar_popup_test.py
```

Result: OK. Power menu instances and calendar dates. Stand-ins for `wofi`, `systemctl`
and `loginctl`: no window opens and no power action runs.

## Waybar Media

```sh
python3 tests/waybar_media_test.py
```

Result: OK. Stand-in players on a private D-Bus session.

## Theming

```sh
python3 -m unittest discover -s tests/theme
```

Result: OK. Uses temporary directories only.

## Installer and Updater

```sh
bash tests/install_safety_test.sh
python3 tests/system_update_test.py
```

Result: OK. Temporary homes, and stand-ins for every updater command.

## Brave

`brave/brave-flags.conf` holds the options for every start. To see whether video is
decoded by the GPU, play one and look at `brave://media-internals`: the decoder is
`VaapiVideoDecoder`. "Video Decode: Hardware accelerated" in `brave://gpu` is not proof.

```sh
tests/perf/brave.py whatsapp        # record 30 s while you use it
tests/perf/brave.py --compare
```

The script reads process counters only: no page, message or sound. Results are kept in
`~/.local/state/brave-measurements.jsonl`.

To undo the NVIDIA decoding, comment out the `--enable-features` line and restart Brave.

## Disabled Local Service

`horizon-server-eldoria-2`, a systemd user service, was disabled on 2026-12-30. It
restarted for ever because its server version is not completely installed. Its files are
untouched. Reinstall that version from the launcher, then:

```sh
systemctl --user enable --now horizon-server-eldoria-2
```
