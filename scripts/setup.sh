#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/engine.sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
scripts/db.sh
"$DESKFORGE_ENGINE" build -t "$DESKFORGE_IMAGE" desktop
# Copy only the trusted client's assets from the image, never from a user's desktop.
scratch=$("$DESKFORGE_ENGINE" create "$DESKFORGE_IMAGE")
trap '"$DESKFORGE_ENGINE" rm "$scratch" >/dev/null' EXIT
mkdir -p instance/novnc
"$DESKFORGE_ENGINE" cp "$scratch:/usr/share/novnc/." instance/novnc
scripts/install-agent.sh
echo "Готово. Запустите ./scripts/run.sh"
