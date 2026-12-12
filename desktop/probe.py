"""Read one pixel over RFB inside the desktop. Never export screen data."""

import socket
import struct
from pathlib import Path

processes = set()
for path in Path("/proc").glob("[0-9]*/stat"):
    try:
        fields = path.read_text().split()
    except (FileNotFoundError, ProcessLookupError):
        continue
    if fields[2] not in {"Z", "T", "D"}:
        processes.add(fields[1])
if not {"(xfce4-session)", "(xfwm4)", "(xfdesktop)"} <= processes:
    raise SystemExit(1)

with socket.create_connection(("127.0.0.1", 5900), timeout=2) as sock:
    stream = sock.makefile("rb")

    def read(size):
        data = stream.read(size)
        if len(data) != size:
            raise SystemExit(1)
        return data

    if not read(12).startswith(b"RFB "):
        raise SystemExit(1)
    sock.sendall(b"RFB 003.008\n")
    if 1 not in read(read(1)[0]):
        raise SystemExit(1)
    sock.sendall(b"\x01")
    if read(4) != bytes(4):
        raise SystemExit(1)
    sock.sendall(b"\x01")  # shared, keep existing clients connected
    info = read(24)
    read(min(int.from_bytes(info[20:], "big"), 4096))
    sock.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, 1, 1))
    if read(4) != b"\x00\x00\x00\x01":
        raise SystemExit(1)
    if read(12) != struct.pack(">HHHHi", 0, 0, 1, 1, 0):
        raise SystemExit(1)
    read(info[4] // 8)
