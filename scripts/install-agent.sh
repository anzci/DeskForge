#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
DESKFORGE_IMAGE="${DESKFORGE_IMAGE:-localhost/deskforge-desktop:v9}"
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
mkdir -p "$unit_dir"
# Escape systemd specifiers and quoted path characters.
project="${PWD//%/%%}"
project="${project//\\/\\\\}"
project="${project//\"/\\\"}"

cat > "$unit_dir/deskforge-agent.socket" <<'UNIT'
[Unit]
Description=DeskForge desktop socket

[Socket]
ListenStream=%t/deskforge/desktop.sock
SocketMode=0600
DirectoryMode=0700

[Install]
WantedBy=sockets.target
UNIT

cat > "$unit_dir/deskforge-agent.service" <<UNIT
[Unit]
Description=DeskForge desktop agent
Requires=deskforge-agent.socket
After=deskforge-agent.socket

[Service]
Type=exec
WorkingDirectory=$project
ExecStart="$project/.venv/bin/python" desktop_agent.py
Environment=DESKFORGE_ENGINE=podman
Environment="DESKFORGE_IMAGE=$DESKFORGE_IMAGE"
KillMode=process
UNIT

systemctl --user daemon-reload
systemctl --user enable --now deskforge-agent.socket
if systemctl --user is-active --quiet deskforge-agent.service; then
    systemctl --user restart deskforge-agent.service
fi
