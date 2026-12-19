#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# The per-user disk is mounted inside Podman's rootless namespace.
export DESKFORGE_ENGINE=podman
export DESKFORGE_IMAGE="${DESKFORGE_IMAGE:-localhost/deskforge-desktop:v9}"
for dependency in podman pasta systemd-run mkfs.ext4 fuse2fs; do
    command -v "$dependency" >/dev/null || { echo "Нужна утилита $dependency" >&2; exit 1; }
done
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
scripts/db.sh
"$DESKFORGE_ENGINE" build --network host --http-proxy=false -t "$DESKFORGE_IMAGE" desktop
# Copy only the trusted client's assets from the image, never from a user's desktop.
scratch=$("$DESKFORGE_ENGINE" create "$DESKFORGE_IMAGE")
trap '"$DESKFORGE_ENGINE" rm "$scratch" >/dev/null' EXIT
mkdir -p instance/novnc
"$DESKFORGE_ENGINE" cp "$scratch:/usr/share/novnc/." instance/novnc
scripts/install-agent.sh
echo "Готово. Запустите ./scripts/run.sh"
