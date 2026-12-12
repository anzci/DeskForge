"""Личный контейнер и передача VNC через авторизованный WebSocket."""

import os
import subprocess
import threading
import time
from pathlib import Path

import psycopg
from simple_websocket import ConnectionClosed

from disks import home_disk

PROBE = (Path(__file__).parent / "desktop/probe.py").read_text()


class DesktopUnavailable(RuntimeError):
    pass


class Desktops:
    def __init__(self, dsn, engine, image):
        self.dsn = dsn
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

    def ensure(self, username, restart=False):
        with psycopg.connect(self.dsn) as conn:
            # Serialize starts for the same account, including across web workers.
            (desk_id,) = conn.execute(
                "SELECT desktop_id FROM accounts WHERE username=%s FOR UPDATE",
                (username,),
            ).fetchone()
            name = f"deskforge-{desk_id}"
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
                        "--read-only",
                        "--read-only-tmpfs=false",
                        "--cap-drop",
                        "ALL",
                        "--security-opt",
                        "no-new-privileges",
                        "--user",
                        "1000:1000",
                        "--memory",
                        "256m",
                        "--memory-swap",
                        "256m",
                        "--cpus",
                        "1",
                        "--pids-limit",
                        "256",
                        "--volume",
                        f"{home}:/home/deskforge",
                        self.image,
                    )
                elif restart:
                    run("restart", "--time", "4", name)
                elif running != "true":
                    run("start", name)
                deadline = time.monotonic() + 22
                while self.status(desk_id) != "Работает":
                    if time.monotonic() >= deadline:
                        raise DesktopUnavailable("Графическая сессия не отвечает.")
                    time.sleep(0.6)
            except (OSError, subprocess.SubprocessError) as exc:
                raise DesktopUnavailable("Рабочий стол пока не запустился.") from exc

    def bridge(self, desktop_id, ws, is_active):
        command = [
            self.engine,
            "exec",
            "-i",
            f"deskforge-{desktop_id}",
            "nc",
            "127.0.0.1",
            "5900",
        ]
        with subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0
        ) as proc:

            def send_screen():
                try:
                    while chunk := os.read(proc.stdout.fileno(), 65536):
                        ws.send(chunk)
                except (ConnectionClosed, OSError):
                    pass
                finally:
                    if ws.connected:
                        try:
                            ws.close()
                        except (ConnectionClosed, OSError):
                            pass

            reader = threading.Thread(target=send_screen, daemon=True)
            reader.start()
            try:
                next_check = time.monotonic() + 5
                while ws.connected:
                    if time.monotonic() >= next_check:
                        if not is_active():
                            break
                        next_check = time.monotonic() + 5
                    frame = ws.receive(timeout=1)
                    if frame is not None:
                        if not isinstance(frame, bytes):
                            break
                        view = memoryview(frame)
                        while view:
                            view = view[proc.stdin.write(view) :]
            except (ConnectionClosed, BrokenPipeError):
                pass
            finally:
                proc.stdin.close()
                if proc.poll() is None:
                    proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                reader.join(timeout=3)
