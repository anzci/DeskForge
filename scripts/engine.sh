# Sourced by setup.sh and run.sh.
if [[ -z "${DESKFORGE_ENGINE:-}" ]]; then
    if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
        DESKFORGE_ENGINE=docker
    elif command -v podman >/dev/null && podman info >/dev/null 2>&1; then
        DESKFORGE_ENGINE=podman
    else
        echo "Нужен работающий Docker или Podman с доступом от текущего пользователя." >&2
        exit 1
    fi
fi
export DESKFORGE_ENGINE
export DESKFORGE_IMAGE="${DESKFORGE_IMAGE:-localhost/deskforge-desktop:v1}"
