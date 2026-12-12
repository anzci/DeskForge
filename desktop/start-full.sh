#!/bin/bash
set -eu

mkdir -p "$HOME/.config/xfce4"
helpers="$HOME/.config/xfce4/helpers.rc"
old_helpers=$'WebBrowser=dillo\nTerminalEmulator=xfce4-terminal\nFileManager=Thunar'
if [[ ! -f "$helpers" || $(<"$helpers") == "$old_helpers" ]]; then
    printf "WebBrowser=deskforge-firefox\nTerminalEmulator=xfce4-terminal\nFileManager=Thunar\n" > "$helpers"
fi

exec /usr/local/bin/start-desktop
