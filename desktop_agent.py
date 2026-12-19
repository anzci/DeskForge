"""Host-side agent for Podman, personal disks and VNC."""

import logging
import os
import socket
import socketserver
import subprocess
import time
from pathlib import Path
from selectors import EVENT_READ, DefaultSelector
from uuid import UUID

from database import INSTANCE
from desktop_client import DesktopUnavailable, read_message, send_message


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


PROBE = (Path(__file__).parent / "desktop/probe.py").read_text()


class DesktopHost:
    def __init__(self, engine, image):
        self.engine = engine
        self.image = image

    def status(self, desktop_id):
        name = f"deskforge-{desktop_id}"
        try:
            state = subprocess.run(
                [
                    self.engine,
                    "container",
                    "inspect",
                    "--format",
                    "{{.State.Status}}",
                    name,
                ],
                capture_output=True,
                text=True,
                timeout=4,
                check=False,
            )
            if state.returncode:
                if "no such" in state.stderr.lower():
                    return "Не создан"
                return "Не удалось проверить"
            if state.stdout.strip() != "running":
                return "Остановлен"
            result = subprocess.run(
                [self.engine, "exec", name, "python3", "-c", PROBE],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=6,
                check=False,
            )
            return "Работает" if result.returncode == 0 else "Нет отклика"
        except subprocess.TimeoutExpired:
            return "Нет отклика"
        except OSError:
            return "Не удалось проверить"

    def stop(self, desktop_id):
        subprocess.run(
            [self.engine, "stop", "--ignore", "--time", "8", f"deskforge-{desktop_id}"],
            check=True,
            capture_output=True,
            timeout=15,
        )

    def disk(self, desktop_id):
        target = INSTANCE / "disks" / f"deskforge-{desktop_id}"
        result = subprocess.run(
            [
                self.engine,
                "unshare",
                "sh",
                "-c",
                'mountpoint -q "$1" && stat -f -c "%S %b %f" "$1"',
                "sh",
                str(target),
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if result.returncode:
            return None
        size, blocks, free = map(int, result.stdout.split())
        return {"used": size * (blocks - free), "total": size * blocks}

    def metrics(self, desktop_id):
        command = [
            self.engine,
            "stats",
            "--interval",
            "1",
            "--no-reset",
            "--format",
            "{{.CPUPerc}} {{.MemPerc}}",
            f"deskforge-{desktop_id}",
        ]
        # The first report is a lifetime average. Read the next sample.
        try:
            limit = subprocess.run(
                [
                    self.engine,
                    "inspect",
                    "--format",
                    "{{.HostConfig.Memory}}",
                    f"deskforge-{desktop_id}",
                ],
                capture_output=True,
                text=True,
                timeout=4,
                check=True,
            )
            memory_limit = int(limit.stdout) // 1024**2
            with subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0
            ) as proc:
                try:
                    deadline = time.monotonic() + 4
                    data = bytearray()
                    with DefaultSelector() as selector:
                        selector.register(proc.stdout, EVENT_READ)
                        while selector.select(max(0, deadline - time.monotonic())):
                            chunk = proc.stdout.read(1024)
                            if not chunk:
                                break
                            data.extend(chunk)
                            if data.count(b"\n") >= 2:
                                cpu, memory = data.splitlines()[1].decode().split()
                                return {
                                    "cpu": float(cpu.rstrip("%")),
                                    "memory": float(memory.rstrip("%")),
                                    "memory_limit_mib": memory_limit,
                                }
                            if time.monotonic() >= deadline:
                                break
                finally:
                    proc.kill()
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        return None

    def remove(self, desktop_id):
        name = f"deskforge-{desktop_id}"

        def run(*args, check=True):
            return subprocess.run(
                [self.engine, *args],
                check=check,
                capture_output=True,
                text=True,
                timeout=30,
            )

        try:
            names = run("ps", "-a", "--format", "{{.Names}}").stdout.splitlines()
            backups = [
                candidate
                for candidate in names
                if candidate in {f"{name}-legacy", f"{name}-prelockfix"}
                or candidate.startswith(f"{name}-legacy-")
            ]
            run("rm", "--force", "--ignore", "--time", "3", name, *backups)
            volume = f"{name}-home"
            exists = run("volume", "exists", volume, check=False)
            if exists.returncode == 0:
                run("volume", "rm", volume)
            elif exists.returncode != 1:
                exists.check_returncode()
            remove_home_disk(name)
        except (OSError, subprocess.SubprocessError) as exc:
            raise DesktopUnavailable("Не удалось удалить рабочий стол.") from exc

    def ensure(self, desktop_id, restart=False):
        name = f"deskforge-{desktop_id}"
        try:

            def run(*args, check=True):
                return subprocess.run(
                    [self.engine, *args],
                    capture_output=True,
                    check=check,
                    text=True,
                    timeout=30,
                )

            state = run(
                "container",
                "inspect",
                "--format",
                "{{.State.Running}} {{.Config.Image}}",
                name,
                check=False,
            )
            running, _, image = state.stdout.strip().partition(" ")
            upgrade = bool(image and image != self.image)
            if upgrade and (restart or running != "true"):
                # Reuse the home volume, keep the old writable layer for rollback.
                run("image", "inspect", self.image)
                if running == "true":
                    run("stop", "--time", "4", name)
                run("rename", name, f"{name}-legacy-{time.time_ns()}")
                running = ""
            if self.engine != "podman":
                raise DesktopUnavailable("Для дисков с квотой нужен Podman")
            if running != "true":
                home = home_disk(name)
            if not running:
                run(
                    "run",
                    "-d",
                    "--init",
                    "--tmpfs",
                    "/tmp:rw,nosuid,nodev,size=128m,mode=1777",
                    "--hostname",
                    "alpine",
                    "--restart",
                    "on-failure:3",
                    "--pull=never",
                    "--http-proxy=false",
                    "--name",
                    name,
                    "--network",
                    "pasta:-t,none,-u,none,-T,none,-U,none",
                    # Firefox content processes need writable shared memory.
                    "--shm-size",
                    "128m",
                    "--read-only",
                    "--read-only-tmpfs=true",
                    "--cap-drop",
                    "ALL",
                    # Let Firefox create its own nested sandbox.
                    "--cap-add",
                    "SYS_CHROOT",
                    "--security-opt",
                    "no-new-privileges",
                    "--user",
                    "1000:1000",
                    "--memory",
                    "1024m",
                    "--memory-swap",
                    "1024m",
                    "--cpus",
                    "1",
                    "--pids-limit",
                    "768",
                    "--volume",
                    f"{home}:/home/deskforge",
                    self.image,
                )
            elif restart:
                run("restart", "--time", "4", name)
            elif running != "true":
                run("start", name)
            deadline = time.monotonic() + 22
            while self.status(desktop_id) != "Работает":
                if time.monotonic() >= deadline:
                    raise DesktopUnavailable("Графическая сессия не отвечает.")
                time.sleep(0.6)
        except (OSError, subprocess.SubprocessError) as exc:
            raise DesktopUnavailable("Рабочий стол пока не запустился.") from exc

    def vnc_command(self, desktop_id):
        return [
            self.engine,
            "exec",
            "-i",
            f"deskforge-{desktop_id}",
            "nc",
            "127.0.0.1",
            "5900",
        ]


class DesktopHandler(socketserver.StreamRequestHandler):
    def handle(self):
        conn = self.request
        conn.settimeout(5)
        try:
            message = read_message(self.rfile)
            desktop_id = UUID(message["id"])
            action = message["action"]
            restart = message.get("restart", False)
            if type(restart) is not bool:
                raise ValueError("Invalid restart flag")
        except (KeyError, OSError, TypeError, ValueError, AttributeError):
            return

        host = self.server.host
        try:
            if action == "vnc":
                # Send the JSON header before the child writes raw VNC.
                send_message(conn, {"result": None})
                conn.setblocking(True)
                subprocess.run(
                    host.vnc_command(desktop_id), stdin=conn, stdout=conn, check=True
                )
                return
            if action == "ensure":
                result = host.ensure(desktop_id, restart)
            elif action == "status":
                result = host.status(desktop_id)
            elif action == "stop":
                result = host.stop(desktop_id)
            elif action == "disk":
                result = host.disk(desktop_id)
            elif action == "metrics":
                result = host.metrics(desktop_id)
            elif action == "remove":
                result = host.remove(desktop_id)
            else:
                raise DesktopUnavailable("Неизвестная операция рабочего стола.")
            send_message(conn, {"result": result})
        except (DesktopUnavailable, OSError, subprocess.SubprocessError):
            logging.getLogger(__name__).exception(
                "Desktop %s failed for %s", action, desktop_id
            )
            if action != "vnc":
                try:
                    send_message(
                        conn, {"error": "Операция рабочего стола не выполнена."}
                    )
                except OSError:
                    pass


def main():
    if (
        os.environ.get("LISTEN_PID") != str(os.getpid())
        or os.environ.get("LISTEN_FDS") != "1"
    ):
        raise RuntimeError("Start DeskForge through its systemd socket")

    with socketserver.ThreadingUnixStreamServer(
        "", DesktopHandler, bind_and_activate=False
    ) as server:
        server.socket.close()
        server.socket = socket.socket(fileno=3)
        server.daemon_threads = True
        server.host = DesktopHost(
            os.environ.get("DESKFORGE_ENGINE", "podman"),
            os.environ.get("DESKFORGE_IMAGE", "localhost/deskforge-desktop:v9"),
        )
        server.serve_forever()


if __name__ == "__main__":
    main()
