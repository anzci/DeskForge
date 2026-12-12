# The per-user disk is mounted inside Podman's rootless namespace.
export DESKFORGE_ENGINE=podman
export DESKFORGE_IMAGE="${DESKFORGE_IMAGE:-localhost/deskforge-desktop:v5}"
for dependency in podman pasta systemd-run mkfs.ext4 fuse2fs; do
    command -v "$dependency" >/dev/null || { echo "Нужна утилита $dependency" >&2; exit 1; }
done
