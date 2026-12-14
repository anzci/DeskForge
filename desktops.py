"""Личный контейнер и передача VNC через авторизованный WebSocket."""

import subprocess
import time
from pathlib import Path
from selectors import EVENT_READ, DefaultSelector

from desktop_client import DesktopUnavailable
from disks import INSTANCE, home_disk, remove_home_disk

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
                    "--name",
                    name,
                    "--network",
                    "pasta:-t,none,-u,none,-T,10809",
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
