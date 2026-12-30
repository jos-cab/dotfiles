-- Written by `sys-theme`. Without it, plain Catppuccin Mocha is used.
local ok, theme = pcall(dofile, vim.fn.stdpath("config") .. "/theme.lua")
if not ok then
  theme = { flavour = "mocha", colors = {} }
end

return {
  {
    "catppuccin/nvim",
    name = "catppuccin",
    priority = 1000,
    opts = {
      flavour = theme.flavour,
      background = {
        light = "latte",
        dark = "mocha",
      },
      transparent_background = false,
      show_end_of_buffer = false,
      term_colors = false,
      dim_inactive = {
        enabled = true,
        shade = "dark",
        percentage = 0.15,
      },
      color_overrides = { [theme.flavour] = theme.colors },
      integrations = {
        cmp = true,
        gitsigns = true,
        nvimtree = true,
        treesitter = true,
        notify = false,
        mini = {
          enabled = true,
          indentscope_color = "",
        },
      },
    },
  },
  {
    "LazyVim/LazyVim",
    opts = {
      colorscheme = "catppuccin-" .. theme.flavour,
    },
  },
}
