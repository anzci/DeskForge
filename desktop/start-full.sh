#!/bin/bash
set -eu

mkdir -p "$HOME/.config/xfce4"
helpers="$HOME/.config/xfce4/helpers.rc"
old_helpers=$'WebBrowser=dillo\nTerminalEmulator=xfce4-terminal\nFileManager=Thunar'
if [[ ! -f "$helpers" || $(<"$helpers") == "$old_helpers" ]]; then
    printf "WebBrowser=deskforge-firefox\nTerminalEmulator=xfce4-terminal\nFileManager=Thunar\n" > "$helpers"
fi

panel_dir="$HOME/.config/xfce4/xfconf/xfce-perchannel-xml"
panel_config="$panel_dir/xfce4-panel.xml"
panel_marker="$HOME/.config/xfce4/.deskforge-panel-v1"
if [[ ! -f "$panel_marker" ]]; then
    mkdir -p "$panel_dir"
    if [[ -f "$panel_config" && ! -e "$panel_config.before-deskforge" ]]; then
        cp -p "$panel_config" "$panel_config.before-deskforge"
    fi
    cp /etc/xdg/xfce4/panel/default.xml "$panel_config.new"
    mv "$panel_config.new" "$panel_config"
    touch "$panel_marker"
fi

exec /usr/local/bin/start-desktop
