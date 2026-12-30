-- appearance.lua - Look and feel
-- From appearance.conf.bak:8-76
-- Refer to https://wiki.hypr.land/Configuring/Basics/Variables/
-- Colours, font and cursor come from the active theme (theming/README.md).
-- The values after "or" are only used before a theme has been applied.
local ok, theme = pcall(require, "theme")
if not ok then theme = {} end

hl.config({
    general = {
        gaps_in  = 5,
        gaps_out = 10,
        border_size = 2,
        ["col.active_border"]   = theme.active_border or "rgba(81757dee)",
        ["col.inactive_border"] = theme.inactive_border or "rgba(30363baa)",
        resize_on_border = true,
        allow_tearing  = true,
        layout = "dwindle",
    },
    decoration = {
        rounding       = 12,
        rounding_power = 2,
        active_opacity   = 1.0,
        inactive_opacity = 0.95,
        shadow = {
            enabled      = false,
            range        = 8,
            render_power = 3,
            color        = theme.shadow or "rgba(272a2eee)",
        },
        blur = {
            enabled           = false,
            size              = 6,
            passes            = 2,
            new_optimizations = true,
            xray              = false,
            ignore_opacity    = false,
            vibrancy          = 0.2,
            vibrancy_darkness = 0.5,
            contrast          = 1.0,
            brightness        = 1.0,
            noise             = 0.02,
        },
    },
    misc = {
        force_default_wallpaper = 0,
        font_family             = theme.font_family or "JetBrainsMono Nerd Font",
        disable_hyprland_logo   = true,
        disable_splash_rendering = true,
        background_color = theme.background or "rgba(272a2eff)",
        -- vrr = 1, -- uncomment to enable
    },
})
