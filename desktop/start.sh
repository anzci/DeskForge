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

# A stopped session can leave an X lock with a reused process ID.
rm -f /tmp/.X0-lock /tmp/.X11-unix/X0
export XDG_RUNTIME_DIR=/tmp/deskforge-runtime
mkdir -p -m 700 "$XDG_RUNTIME_DIR"
mkdir -p "$HOME/Desktop" "$HOME/Documents" "$HOME/Downloads"
mkdir -p "$HOME/.config/xfce4" "$HOME/Pictures" "$HOME/Music" "$HOME/Videos"
# All processes belong to one session. Stop if any component exits.
Xvfb :0 -screen 0 1440x900x24 -nolisten tcp -noreset &
display_pid=$!
until xrdb -query >/dev/null 2>&1; do kill -0 "$display_pid"; sleep 0.1; done
dbus-run-session -- startxfce4 &
x11vnc -display :0 -listen 127.0.0.1 -no6 -nopw -forever -shared -noshm -noxdamage -repeat -rfbport 5900 -quiet &
wait -n
exit 1
