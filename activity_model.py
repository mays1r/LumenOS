"""Local Linux usage samples and Niri events. No command lines or arguments."""

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

import nimb_model as stats


@dataclass(frozen=True, slots=True)
class Process:
    pid: int
    name: str
    started: int
    ticks: int
    memory: int


@dataclass(frozen=True, slots=True)
class Window:
    id: int
    title: str
    app: str
    pid: int | None


def clean(value):
    if not isinstance(value, str):
        return ""
    return " ".join("".join(x if x.isprintable() else " " for x in value[:384]).split())


def process_stat(line, page_size):
    # Linux permits spaces and even ')' inside comm. Times include threads
    # but exclude children. RSS is measured in pages, not bytes.
    prefix, bracket, rest = line.rpartition(")")
    pid, opening, name = prefix.partition("(")
    if not opening or not bracket:
        raise ValueError("invalid task")
    data = rest.split()
    return Process(
        int(pid),
        clean(name),
        int(data[19]),
        int(data[11]) + int(data[12]),
        max(0, int(data[21])) * page_size,
    )


def processes(root=Path("/proc")):
    page = os.sysconf("SC_PAGE_SIZE")
    uid = os.getuid()
    result = {}
    for folder in root.iterdir():
        if not folder.name.isdecimal():
            continue
        try:
            if folder.stat().st_uid != uid:
                continue
            task = process_stat((folder / "stat").read_text(errors="replace"), page)
            if str(task.pid) == folder.name:
                result[task.pid] = task
        except (ValueError, IndexError, OSError):
            # Exiting tasks and hidepid mounts are routine.
            continue
    return result


def cpu_shares(previous, current, elapsed):
    if elapsed <= 0:
        return {}
    result = {}
    for pid, task in current.items():
        old = previous.get(pid)
        if old and old.started == task.started and task.ticks >= old.ticks:
            result[pid] = min(1.0, (task.ticks - old.ticks) / elapsed)
    return result


class Sample:
    def __init__(self):
        self.cpu = None
        self.memory = None
        self.disk = None
        self.times = None
        self.tasks = {}
        self.shares = {}

    def update(self):
        current = stats.cpu_times()
        self.cpu = stats.cpu_load(self.times, current)
        self.memory = stats.memory_load()
        try:
            disk = shutil.disk_usage("/")
            self.disk = disk.used / disk.total
        except (OSError, ZeroDivisionError):
            self.disk = None
        tasks = processes()
        elapsed = (current[0] - self.times[0]) if current and self.times else 0
        self.shares = cpu_shares(self.tasks, tasks, elapsed)
        self.times = current
        self.tasks = tasks


def normalize(data):
    if not isinstance(data, dict):
        return None
    identifier = data.get("id")
    if type(identifier) is not int or not (0 <= identifier < 2**64):
        return None
    app = clean(data.get("app_id"))
    if app in ("lumen-start", "lumen-monitor"):
        return None
    pid = data.get("pid")
    title = clean(data.get("title")) or app or "Без названия"
    return Window(identifier, title, app, pid if type(pid) is int and pid > 0 else None)


def update(windows, message):
    """Reduce Niri's event stream, ignoring unrelated updates."""
    if not isinstance(message, dict):
        return False
    data = message.get("WindowsChanged")
    if isinstance(data, dict) and isinstance(data.get("windows"), list):
        windows.clear()
        for item in data["windows"]:
            if window := normalize(item):
                windows[window.id] = window
        return True
    data = message.get("WindowOpenedOrChanged")
    if isinstance(data, dict):
        window = normalize(data.get("window"))
        if window and windows.get(window.id) != window:
            windows[window.id] = window
            return True
    data = message.get("WindowClosed")
    if isinstance(data, dict) and type(data.get("id")) is int:
        return windows.pop(data["id"], None) is not None
    return False


def command(window, action):
    if action not in ("focus-window", "close-window") or not isinstance(window, Window):
        raise ValueError("Недоступное действие")
    if type(window.id) is not int or not (0 <= window.id < 2**64):
        raise ValueError("Неверный номер окна")
    return ["niri", "msg", "action", action, "--id", str(window.id)]


def percent(value):
    return "—" if value is None else f"{100 * value:.1f} %".replace(".", ",")


def size(value):
    if value is None:
        return "—"
    if value >= 2**30:
        return f"{value / 2**30:.1f} ГиБ".replace(".", ",")
    return f"{value / 2**20:.0f} МиБ"
