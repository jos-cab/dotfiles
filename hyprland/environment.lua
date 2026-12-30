-- environment.lua - Environment variables
-- From environment.conf.bak:7-22
-- See https://wiki.hypr.land/Configuring/Advanced-and-Cool/Environment-variables/
local ok, theme = pcall(require, "theme") -- the active theme, see theming/README.md
if not ok then theme = {} end
local cursor_size = tostring(theme.cursor_size or 24)
hl.env("XCURSOR_SIZE", cursor_size)
hl.env("XCURSOR_THEME", theme.cursor_theme or "Qogir-cursors")
hl.env("HYPRCURSOR_SIZE", cursor_size)
hl.env("QT_QPA_PLATFORMTHEME", "qt6ct")
hl.env("LIBVA_DRIVER_NAME", "nvidia")
-- Web apps installed from Brave start through this, and so use brave-flags.conf
hl.env("CHROME_WRAPPER", "/usr/bin/brave")
hl.env("NINEROUTER_URL", "http://localhost:8787")
hl.env("MANROFFOPT", "-c")
hl.env("MANPAGER", "sh -c 'col -bx | bat -l man -p'")
hl.env("RESTIC_REPOSITORY", "rclone:gdrive:Minecraft-Backups/Eldoria 2")
