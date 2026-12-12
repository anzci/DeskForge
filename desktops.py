"""Личный контейнер и передача VNC через авторизованный WebSocket."""

import os
import subprocess
import threading
import time

import psycopg
from simple_websocket import ConnectionClosed


class DesktopUnavailable(RuntimeError):
    pass


class Desktops:
    def __init__(self, dsn, engine, image):
        self.dsn = dsn
        self.engine = engine
        self.image = image

    def ensure(self, username):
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
                    "{{.State.Running}}",
                    name,
                    check=False,
                )
                if state.returncode:
                    run(
                        "run",
                        "-d",
                        "--pull=never",
                        "--name",
                        name,
                        "--network",
                        "none",
                        "--cap-drop",
                        "ALL",
                        "--security-opt",
                        "no-new-privileges",
                        "--user",
                        "1000:1000",
                        "--memory",
                        "768m",
                        "--cpus",
                        "1",
                        "--pids-limit",
                        "256",
                        "--volume",
                        f"{name}-home:/home/deskforge",
                        self.image,
                    )
                elif state.stdout.strip() != "true":
                    run("start", name)
                # Wait for Xfce and the RFB server before showing the connect button.
                run(
                    "exec",
                    name,
                    "sh",
                    "-c",
                    "for i in $(seq 1 80); do "
                    "if pidof xfce4-session >/dev/null && "
                    '[ "$(timeout 1 nc 127.0.0.1 5900 | head -c 3)" = RFB ]; '
                    "then exit 0; fi; sleep 0.2; done; exit 1",
                )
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
