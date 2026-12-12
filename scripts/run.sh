#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
systemctl --user start deskforge-agent.socket
scripts/db.sh
if [[ ! -f instance/novnc/vnc.html ]]; then
    echo "Сначала запустите ./scripts/setup.sh" >&2
    exit 1
fi
exec .venv/bin/flask --app app run --host 127.0.0.1 --port "${PORT:-5050}" --with-threads
