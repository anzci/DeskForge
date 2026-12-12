"""Host-side agent for Podman, personal disks and VNC."""

import logging
import os
import socket
import socketserver
import subprocess
from uuid import UUID

from desktop_client import DesktopUnavailable, read_message, send_message
from desktops import DesktopHost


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
            os.environ.get("DESKFORGE_IMAGE", "localhost/deskforge-desktop:v5"),
        )
        server.serve_forever()


if __name__ == "__main__":
    main()
