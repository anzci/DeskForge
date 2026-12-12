"""Client for the private DeskForge desktop socket."""

import json
import socket
import threading
import time

import psycopg
from simple_websocket import ConnectionClosed


class DesktopUnavailable(RuntimeError):
    pass


def read_message(stream):
    data = stream.readline(4096)
    if not data.endswith(b"\n"):
        raise ValueError("Incomplete desktop agent message")
    return json.loads(data)


def send_message(conn, message):
    conn.sendall(json.dumps(message).encode() + b"\n")


class Desktops:
    def __init__(self, dsn, socket_path):
        self.dsn = dsn
        self.socket_path = socket_path

    def request(self, action, desktop_id, restart=False):
        conn = socket.socket(socket.AF_UNIX)
        try:
            conn.settimeout(3)
            conn.connect(str(self.socket_path))
            conn.settimeout(180 if action in {"ensure", "remove"} else 15)
            send_message(
                conn, {"action": action, "id": str(desktop_id), "restart": restart}
            )
            with conn.makefile("rb", buffering=0) as stream:
                reply = read_message(stream)
            if "result" not in reply:
                raise DesktopUnavailable(
                    reply.get("error", "Ошибка службы рабочих столов.")
                )
            return conn, reply["result"]
        except (OSError, ValueError, DesktopUnavailable) as exc:
            conn.close()
            raise DesktopUnavailable("Ошибка связи со службой рабочих столов.") from exc

    def call(self, action, desktop_id, restart=False):
        conn, result = self.request(action, desktop_id, restart)
        conn.close()
        return result

    def ensure(self, username, restart=False, *, stop=False):
        with psycopg.connect(self.dsn) as conn:
            account = conn.execute(
                "SELECT desktop_id FROM accounts WHERE username=%s FOR UPDATE",
                (username,),
            ).fetchone()
            if account is None:
                raise DesktopUnavailable("Аккаунт удалён.")
            self.call("stop" if stop else "ensure", account[0], restart)

    def remove(self, desktop_id):
        self.call("remove", desktop_id)

    def status(self, desktop_id):
        try:
            return self.call("status", desktop_id)
        except DesktopUnavailable:
            return "Не удалось проверить"

    def disk(self, desktop_id):
        try:
            return self.call("disk", desktop_id)
        except DesktopUnavailable:
            return None

    def overview(self, desktop_id):
        status = self.status(desktop_id)
        metrics = None
        if status in {"Работает", "Нет отклика"}:
            try:
                metrics = self.call("metrics", desktop_id)
            except DesktopUnavailable:
                pass
        return {"status": status, "metrics": metrics}

    def bridge(self, desktop_id, ws, is_active):
        try:
            conn, _ = self.request("vnc", desktop_id)
        except DesktopUnavailable:
            ws.close(reason=1011)
            return
        with conn:
            conn.settimeout(10)

            def send_screen():
                try:
                    while True:
                        try:
                            chunk = conn.recv(65536)
                        except TimeoutError:
                            continue
                        if not chunk:
                            break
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
                        conn.sendall(frame)
            except (ConnectionClosed, OSError):
                pass
            finally:
                try:
                    conn.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                reader.join(timeout=3)
