#!/bin/bash
set -eu
# A stopped session can leave an X lock with a reused process ID.
rm -f /tmp/.X0-lock /tmp/.X11-unix/X0
export XDG_RUNTIME_DIR=/tmp/deskforge-runtime
mkdir -p -m 700 "$XDG_RUNTIME_DIR"
mkdir -p "$HOME/Desktop" "$HOME/Documents" "$HOME/Downloads"
# All three processes belong to one session. Stop if any component exits.
Xvfb :0 -screen 0 1440x900x24 -nolisten tcp -noreset &
display_pid=$!
until xrdb -query >/dev/null 2>&1; do kill -0 "$display_pid"; sleep 0.1; done
dbus-run-session -- startxfce4 &
x11vnc -display :0 -localhost -nopw -forever -shared -noshm -noxdamage -repeat -rfbport 5900 -quiet &
wait -n
exit 1
