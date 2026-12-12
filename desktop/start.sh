#!/bin/sh
set -eu
export XDG_RUNTIME_DIR=/tmp/deskforge-runtime
mkdir -p -m 700 "$XDG_RUNTIME_DIR"
Xvfb :0 -screen 0 1440x900x24 -nolisten tcp -noreset &
until [ -S /tmp/.X11-unix/X0 ]; do sleep 0.1; done
dbus-run-session -- startxfce4 &
# The authenticated portal reaches VNC via container exec. No ports are published.
exec x11vnc -display :0 -localhost -nopw -forever -shared -rfbport 5900 -quiet
