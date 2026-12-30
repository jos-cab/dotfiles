#!/usr/bin/env zsh
# Zsh Plugins Configuration

# ======= Essential Plugins =======
# Fast syntax highlighting for better performance
zinit light zdharma-continuum/fast-syntax-highlighting

# Auto-suggestions while typing
zinit light zsh-users/zsh-autosuggestions

# Additional completions
zinit light zsh-users/zsh-completions

# ======= Plugin Settings =======
# Autosuggestions settings
ZSH_AUTOSUGGEST_HIGHLIGHT_STYLE="fg=$THEME[overlay0]"
ZSH_AUTOSUGGEST_STRATEGY=(history completion)
ZSH_AUTOSUGGEST_BUFFER_MAX_SIZE=20

# Syntax highlighting settings - with the palette of the active theme (environment.zsh)
FAST_HIGHLIGHT_STYLES[default]='none'
FAST_HIGHLIGHT_STYLES[unknown-token]="fg=$THEME[red]"
FAST_HIGHLIGHT_STYLES[reserved-word]="fg=$THEME[mauve]"
FAST_HIGHLIGHT_STYLES[alias]="fg=$THEME[green]"
FAST_HIGHLIGHT_STYLES[builtin]="fg=$THEME[green]"
FAST_HIGHLIGHT_STYLES[function]="fg=$THEME[yellow]"
FAST_HIGHLIGHT_STYLES[command]="fg=$THEME[green]"
FAST_HIGHLIGHT_STYLES[precommand]="fg=$THEME[teal]"
FAST_HIGHLIGHT_STYLES[commandseparator]="fg=$THEME[overlay0]"
FAST_HIGHLIGHT_STYLES[hashed-command]="fg=$THEME[teal]"
FAST_HIGHLIGHT_STYLES[path]="fg=$THEME[sky]"
FAST_HIGHLIGHT_STYLES[path_pathseparator]="fg=$THEME[overlay0]"
FAST_HIGHLIGHT_STYLES[globbing]="fg=$THEME[yellow]"
FAST_HIGHLIGHT_STYLES[history-expansion]="fg=$THEME[blue]"
FAST_HIGHLIGHT_STYLES[single-hyphen-option]="fg=$THEME[peach]"
FAST_HIGHLIGHT_STYLES[double-hyphen-option]="fg=$THEME[peach]"
FAST_HIGHLIGHT_STYLES[back-quoted-argument]="fg=$THEME[subtext0]"
FAST_HIGHLIGHT_STYLES[single-quoted-argument]="fg=$THEME[maroon]"
FAST_HIGHLIGHT_STYLES[double-quoted-argument]="fg=$THEME[maroon]"
FAST_HIGHLIGHT_STYLES[dollar-quoted-argument]="fg=$THEME[maroon]"
FAST_HIGHLIGHT_STYLES[dollar-double-quoted-argument]="fg=$THEME[pink]"
FAST_HIGHLIGHT_STYLES[back-double-quoted-argument]="fg=$THEME[pink]"
FAST_HIGHLIGHT_STYLES[back-dollar-quoted-argument]="fg=$THEME[pink]"
FAST_HIGHLIGHT_STYLES[assign]="fg=$THEME[subtext0]"
FAST_HIGHLIGHT_STYLES[redirection]="fg=$THEME[mauve]"
FAST_HIGHLIGHT_STYLES[comment]="fg=$THEME[overlay0]"
FAST_HIGHLIGHT_STYLES[variable]="fg=$THEME[teal]"