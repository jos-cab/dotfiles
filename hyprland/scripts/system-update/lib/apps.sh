#!/usr/bin/env bash
# Spicetify and BetterDiscord: an update of Spotify or Discord removes both.
# Neither task closes a running application, and themes, extensions, plugins and
# custom CSS stay in ~/.config, which neither tool rewrites.

# Both tools install themselves outside the usual PATH.
PATH="$PATH:$HOME/.spicetify:$HOME/.local/bin"

# Show a command's output, log it, and leave it in $OUTPUT.
run_logged() {
    local rc=0
    OUTPUT="$("$@" 2>&1 </dev/null | tee /dev/stderr)" || rc=$?
    log_block <<< "$OUTPUT"
    return "$rc"
}

spotify_is_patched() { [[ -d "$1/Apps/xpui" ]]; }

update_spicetify() {
    step "Spotify — Spicetify"
    if ! need_cmd spicetify; then
        skip "spicetify not installed"
        record "spicetify" "SKIP" "not installed"
        return 0
    fi
    if [[ ! -f "${XDG_CONFIG_HOME:-$HOME/.config}/spicetify/config-xpui.ini" ]]; then
        skip "spicetify has never been set up — run: spicetify backup apply"
        record "spicetify" "SKIP" "not set up"
        return 0
    fi

    local spotify patched_before=0 problem="" note=""
    spotify="$(spicetify config spotify_path 2>/dev/null </dev/null)"
    spotify="${spotify/#\$HOME/$HOME}"
    spotify="${spotify%/}"
    if [[ ! -d "$spotify/Apps" ]]; then
        skip "Spotify not found (${spotify:-no path configured})"
        record "spicetify" "SKIP" "Spotify not found"
        return 0
    fi
    spotify_is_patched "$spotify" && patched_before=1

    # `spicetify update` replaces its own binary, then patches Spotify again and
    # restarts it; that restart cannot be turned off.
    if pacman -Qo "$(readlink -f "$(command -v spicetify)")" &>/dev/null; then
        info "spicetify itself is updated by its package"
    elif pgrep -x spotify &>/dev/null; then
        note="Spotify is open: close it to update spicetify itself"
        warn_msg "$note"
    elif ! run_logged spicetify --no-restart update \
        || [[ "$OUTPUT" == *"Cannot fetch latest release"* ]]; then
        problem="could not update spicetify itself"
        fail "$problem"
    fi

    if ! spotify_is_patched "$spotify"; then
        info "Spotify is not patched — applying Spicetify again"
        run_logged spicetify --no-restart backup apply || problem="spicetify backup apply failed"
        spotify_is_patched "$spotify" || problem="Spotify is still not patched"
    fi

    if [[ -n "$problem" ]]; then
        fail "$problem"
        record "spicetify" "FAIL" "$problem"
        return 1
    fi
    if (( patched_before )); then
        ok "Spotify is patched"
    else
        ok "Spotify patched again; restart it if it is open"
    fi
    if [[ -n "$note" ]]; then
        record "spicetify" "WARN" "$note"
    else
        record "spicetify" "OK"
    fi
}

update_betterdiscord() {
    step "Discord — BetterDiscord"
    if ! need_cmd bdcli; then
        skip "bdcli not installed"
        record "betterdiscord" "SKIP" "not installed"
        return 0
    fi
    if [[ ! -f "${XDG_CONFIG_HOME:-$HOME/.config}/BetterDiscord/data/betterdiscord.asar" ]]; then
        skip "BetterDiscord has never been installed — run: bdcli install"
        record "betterdiscord" "SKIP" "not set up"
        return 0
    fi

    local problem="" note="" installs path process
    # Does nothing if the version is the latest.
    if ! run_logged bdcli update; then
        problem="could not update BetterDiscord"
        fail "$problem"
    fi

    if ! installs="$(bdcli discover installs 2>/dev/null </dev/null)"; then
        problem="could not look for Discord"
        fail "$problem"
    fi
    # CHANNEL  VERSION  TYPE  BD INJECTED  PATH, separated by two or more spaces
    while IFS=$'\t' read -r process path; do
        [[ -n "$path" ]] || continue
        # `bdcli install` kills Discord, which would end a call.
        if pgrep -x "${process// /}" &>/dev/null; then
            note="$process is open without BetterDiscord: close it and run this again"
            warn_msg "$note"
            continue
        fi
        info "BetterDiscord is missing from $path — installing"
        if ! run_logged bdcli install --path "$path"; then
            problem="could not install into $process"
            fail "$problem"
        fi
    done < <(awk -F '  +' 'BEGIN { OFS = "\t" } $4 == "no" { print $1, $5 }' <<< "$installs")

    if [[ -n "$problem" ]]; then
        record "betterdiscord" "FAIL" "$problem"
        return 1
    fi
    if [[ -n "$note" ]]; then
        record "betterdiscord" "WARN" "$note"
    else
        ok "BetterDiscord is up to date"
        record "betterdiscord" "OK"
    fi
}
