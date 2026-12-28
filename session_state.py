"""Per-compositor, per-clone state with no PID files or privileged processes."""

import fcntl
import hashlib
import json
import os
import signal
import socket
import subprocess as sp
from contextlib import suppress
from pathlib import Path

import engine as e


def directory():
    token = str(e.HOME) + "\0" + os.getenv("NIRI_SOCKET", "")
    key = hashlib.sha256(token.encode()).hexdigest()[:16]
    base = os.getenv("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    folder = Path(base) / ("lumen-" + key)
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid():
        raise OSError("Недоступен каталог сеанса")
    return folder


def state(name):
    try:
        root = directory()
        value = json.loads((root / (name + ".json")).read_text())
        with (root / (name + ".lock")).open("rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        pass
    return {}


def request_stop(name):
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as conn:
            conn.settimeout(0.2)
            conn.sendto(b"stop", str(directory() / (name + ".sock")))
            return True
    except OSError:
        return False


def notify(title, text):
    with suppress(OSError):
        sp.Popen(
            ["notify-send", "-a", "LumenOS", "-t", "4600", "--", title, text],
            stdout=sp.DEVNULL,
            stderr=sp.DEVNULL,
        )


class Slot:
    """Hold an exclusive lease for as long as the requesting application is alive."""

    def __init__(self, name):
        self.name = name
        root = directory()
        self.status = root / (name + ".json")
        self.path = root / (name + ".sock")
        self.lock = root / (name + ".lock")
        self.owner = False

    def __enter__(self):
        self.handle = self.lock.open("ab")
        try:
            fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return self
        self.owner = True
        self.status.unlink(missing_ok=True)
        self.path.unlink(missing_ok=True)
        self.command = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.compositor = socket.socket(socket.AF_UNIX)
        try:
            self.command.bind(str(self.path))
            self.compositor.connect(os.environ["NIRI_SOCKET"])
        except BaseException:
            self.__exit__()
            raise
        return self

    def watch(self, stop):
        from gi.repository import GLib

        def quit(*_):
            stop()
            return False

        def receive(*_):
            if self.command.recv(32) == b"stop":
                stop()
            return True

        for conn, callback in ((self.command, receive), (self.compositor, quit)):
            GLib.io_add_watch(
                conn.fileno(),
                GLib.PRIORITY_DEFAULT,
                GLib.IO_IN | GLib.IO_ERR | GLib.IO_HUP,
                callback,
            )
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, quit)

    def publish(self, **info):
        if not self.owner:
            raise RuntimeError("Служба уже запущена")
        e.atomic(self.status, json.dumps(info, ensure_ascii=False))

    def __exit__(self, *_):
        try:
            if self.owner:
                self.command.close()
                self.compositor.close()
                self.status.unlink(missing_ok=True)
                self.path.unlink(missing_ok=True)
                self.owner = False
        finally:
            self.handle.close()
