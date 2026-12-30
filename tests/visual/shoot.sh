#!/usr/bin/env bash
# Screenshot the galleries with a theme, in a separate home and an existing test compositor.
# Usage: shoot.sh THEME OUTPUT_DIR [gtk3|gtk4|adw|qt5|qt6][-popup]...
# WAYLAND_DISPLAY and XDG_RUNTIME_DIR must point at a compositor you do not mind using,
# such as a nested Hyprland. PRE=script runs in the new home before the programs start.
set -euo pipefail
here=$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")
theme=$1 out=$2
shift 2
[ $# -gt 0 ] || set -- gtk3 gtk4 adw qt5 qt6 gtk3-popup adw-popup qt5-popup qt6-popup
mkdir -p "$out"
home=$(mktemp -d)
trap 'rm -rf "$home"' EXIT
"$here/../../theming/sys-theme" --home "$home" apply "$theme" >/dev/null
if [ -n "${PRE:-}" ]; then (cd "$home" && bash "$PRE"); fi

for name in "$@"; do
    kind=${name%-popup} popup=
    [ "$kind" = "$name" ] || popup=popup
    case $kind in
        gtk3) command=(python3 "$here/gtk3.py") ;;
        gtk4) command=(python3 "$here/gtk4.py" plain) ;;
        adw) command=(python3 "$here/gtk4.py" adw) ;;
        qt5|qt6)
            program="${TMPDIR:-/tmp}/theme-gallery-$kind-$(stat -c %Y "$here/qt.cpp")"
            if [ ! -x "$program" ]; then
                read -ra flags <<< "$(pkg-config --cflags --libs "Qt${kind#qt}Widgets")"
                g++ -std=c++17 -fPIC "$here/qt.cpp" -o "$program" "${flags[@]}"
            fi
            command=("$program") ;;
        *) echo "unknown gallery: $kind" >&2; exit 2 ;;
    esac
    env HOME="$home" XDG_CONFIG_HOME="$home/.config" XDG_DATA_HOME="$home/.local/share" \
        XDG_CACHE_HOME="$home/.cache" GSETTINGS_BACKEND=keyfile ADW_DISABLE_PORTAL=1 GTK_USE_PORTAL=0 \
        QT_QPA_PLATFORM=wayland QT_QPA_PLATFORMTHEME=qt6ct QT_WAYLAND_DISABLE_WINDOWDECORATION=1 \
        "${command[@]}" $popup >"$out/$theme-$name.log" 2>&1 &
    program_pid=$!
    sleep "${WAIT:-2.5}"
    timeout 8 grim ${OUTPUT:+-o "$OUTPUT"} "$out/$theme-$name.png"
    kill "$program_pid"
    wait "$program_pid" 2>/dev/null || true
done
