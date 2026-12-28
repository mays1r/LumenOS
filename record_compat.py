"""Shared-memory path for wf-recorder 0.6 on nested Niri.

Some compositors advertise linux-dmabuf v3. wf-recorder binds v4 on sight
(even with --no-dmabuf), making the compositor close its connection. On
these sessions only, omit the unusable global on the recorder's private
Wayland socket. Frame pixels still travel via wl_shm, never through Python.
"""

import array
import os
import socket
import struct
import subprocess as sp
import threading
from contextlib import suppress


def globals_for_shm(pending):
    """Keep full Wayland messages, including split headers, in native byte order."""
    output = bytearray()
    while len(pending) >= 8:
        _, header = struct.unpack_from("=II", pending)
        size = header >> 16
        if size < 8 or size % 4:
            raise ValueError("Недопустимый размер сообщения Wayland")
        if len(pending) < size:
            break
        message = pending[:size]
        del pending[:size]
        # wl_registry.global(uint name, string interface, uint version)
        if (
            header & 0xFFFF == 0
            and size == 40
            and message[16:36] == b"zwp_linux_dmabuf_v1\0"
            and struct.unpack_from("=I", message, 36)[0] < 4
        ):
            continue
        output.extend(message)
    return output


def relay(src, dest, registry):
    pending = bytearray()
    try:
        while True:
            data, control, flags, _ = src.recvmsg(65536, socket.CMSG_SPACE(1024))
            fds = array.array("i")
            for level, kind, raw in control:
                if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                    fds.frombytes(raw)
            try:
                if not data or flags & socket.MSG_CTRUNC:
                    break
                if registry:
                    pending.extend(data)
                    data = globals_for_shm(pending)
                if data:
                    count = dest.sendmsg([data], control)
                    if count < len(data):
                        dest.sendall(memoryview(data)[count:])
            finally:
                for fd in fds:
                    os.close(fd)
    except (OSError, ValueError):
        pass
    finally:
        for conn in (src, dest):
            with suppress(OSError):
                conn.shutdown(socket.SHUT_RDWR)
        src.close()


def launch(args, **kw):
    path = os.path.join(os.environ["XDG_RUNTIME_DIR"], os.environ["WAYLAND_DISPLAY"])
    server = socket.socket(socket.AF_UNIX)
    here, child = socket.socketpair()
    try:
        server.connect(path)
        with child:
            fd = child.fileno()
            proc = sp.Popen(
                args, pass_fds=(fd,), env=dict(os.environ, WAYLAND_SOCKET=str(fd)), **kw
            )
    except BaseException:
        child.close()
        here.close()
        server.close()
        raise
    for src, dest in ((server, here), (here, server)):
        threading.Thread(
            target=relay, args=(src, dest, src is server), daemon=True
        ).start()
    return proc
