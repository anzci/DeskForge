"""Private 2 GiB ext4 home images in the rootless Podman mount namespace."""

import subprocess
import time
from pathlib import Path

from database import INSTANCE


def home_disk(name):
    directory = INSTANCE / "disks"
    directory.mkdir(mode=0o700, exist_ok=True)
    image = directory / f"{name}.img"
    target = directory / name
    target.mkdir(mode=0o700, exist_ok=True)

    def run(*args, check=True):
        return subprocess.run(
            args, check=check, capture_output=True, text=True, timeout=60
        )

    def mounted():
        return (
            run("podman", "unshare", "mountpoint", "-q", target, check=False).returncode
            == 0
        )

    if mounted():
        return target
    if not image.exists():
        temporary = image.with_suffix(".partial")
        with temporary.open("wb") as file:
            file.truncate(2 * 1024**3)
        options = ["-q", "-m", "0", "-O", "^has_journal", "-E", "root_owner=1000:1000"]
        volume = f"{name}-home"
        exists = run("podman", "volume", "exists", volume, check=False)
        if exists.returncode == 0:
            source = run(
                "podman", "volume", "inspect", "--format", "{{.Mountpoint}}", volume
            )
            options.extend(["-d", Path(source.stdout.strip())])
        elif exists.returncode != 1:
            exists.check_returncode()
        run("podman", "unshare", "mkfs.ext4", *options, temporary)
        temporary.replace(image)

    run(
        "systemd-run",
        "--user",
        "--collect",
        "--unit",
        f"{name}-disk",
        "podman",
        "unshare",
        "fuse2fs",
        "-f",
        "-o",
        "allow_other,nosuid,nodev",
        image,
        target,
    )
    for _ in range(40):
        if mounted():
            return target
        time.sleep(0.1)
    raise OSError("Не удалось подключить домашний диск")


def remove_home_disk(name):
    directory = INSTANCE / "disks"
    target = directory / name
    unit = f"{name}-disk.service"
    state = subprocess.run(
        ["systemctl", "--user", "show", unit, "-p", "LoadState", "--value"],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    if state.stdout.strip() != "not-found":
        subprocess.run(["systemctl", "--user", "stop", unit], check=True, timeout=30)
    # A mounted filesystem is busy and rmdir fails. Keep the image in that case.
    try:
        target.rmdir()
    except FileNotFoundError:
        pass
    target.with_suffix(".img").unlink(missing_ok=True)
    target.with_suffix(".partial").unlink(missing_ok=True)
