"""Inputs for the recorder. Only fixed commands, explicit audio and one output."""

import json
import os
import re
import subprocess as sp
from dataclasses import dataclass
from pathlib import Path

import engine as e


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    width: int
    height: int

    def __str__(self):
        return f"{self.x},{self.y} {self.width}x{self.height}"

    def contains(self, box):
        return (
            self.x <= box.x
            and self.y <= box.y
            and box.x + box.width <= self.x + self.width
            and box.y + box.height <= self.y + self.height
        )


def area(text):
    match = re.fullmatch(r"(-?\d{1,6}),(-?\d{1,6}) (\d{1,5})x(\d{1,5})", text.strip())
    if not match:
        raise ValueError("Не удалось определить границы записи")
    x, y, w, h = map(int, match.groups())
    if not (16 <= w <= 16384 and 16 <= h <= 16384):
        raise ValueError("Выдели область от 16 до 16 384 пикселей по каждой стороне")
    # Shrink inside the selected area, never reveal an extra row of pixels.
    return Box(x, y, w - w % 2, h - h % 2)


def output_boxes():
    displays = json.loads(e.msg("-j", "outputs"))
    return {
        name: Box(*(int(info["logical"][key]) for key in ("x", "y", "width", "height")))
        for name, info in displays.items()
        if info.get("logical")
    }


def choose(outputs, rectangle=None, focused=""):
    if rectangle:
        for name, box in outputs.items():
            if box.contains(rectangle):
                return name, rectangle
        raise ValueError("Выбери область внутри одного экрана")
    if len(outputs) == 1:
        focused = next(iter(outputs))
    if focused not in outputs:
        raise ValueError("Выбери активный экран или выдели область на нём")
    return focused, outputs[focused]


def folder():
    try:
        path = Path(e.run("xdg-user-dir", "VIDEOS", timeout=2).strip())
    except (OSError, RuntimeError, sp.SubprocessError):
        path = Path()
    if not path.is_absolute() or path == Path.home():
        path = Path.home() / "Videos"
    return path / "LumenOS"


def device(root=Path("/sys/class/drm"), devices=Path("/dev/dri")):
    """Match the render node to the Intel PCI vendor, not an assumed card index."""
    for vendor in sorted(root.glob("renderD[0-9]*/device/vendor")):
        node = devices / vendor.parent.parent.name
        try:
            if vendor.read_text().strip() != "0x8086" or not os.access(
                node, os.R_OK | os.W_OK
            ):
                continue
            report = e.run(
                "vainfo", "--display", "drm", "--device", str(node), timeout=3
            )
            if re.search(
                r"VAProfileH264\S*\s*:\s*VAEntrypointEncSlice(?:LP)?\b", report
            ):
                return str(node)
        except (OSError, RuntimeError, sp.SubprocessError):
            continue
    return ""


def needs_shm():
    try:
        info = e.run("wayland-info", "-i", "zwp_linux_dmabuf_v1", timeout=2)
        match = re.search(r"zwp_linux_dmabuf_v1.*?version:\s*(\d+)", info)
        return bool(match and int(match[1]) < 4)
    except (OSError, RuntimeError, sp.SubprocessError):
        return False


def audio_input(mode):
    if mode == "off":
        return []
    command = "get-default-source" if mode == "mic" else "get-default-sink"
    try:
        name = e.run("pactl", command, timeout=3).strip()
        if not name or not name.isprintable() or "\n" in name:
            raise ValueError("Не найдено устройство записи звука")
        if mode == "speaker":
            name += ".monitor"
        elif name.endswith(".monitor"):
            raise ValueError("Выбери микрофон в параметрах звука")
        sources = e.run("pactl", "list", "short", "sources", timeout=3)
        if not any(
            len(cols) > 1 and cols[1] == name
            for cols in (s.split() for s in sources.splitlines())
        ):
            raise ValueError("Выбранный источник звука недоступен")
        return ["--audio-backend=pulse", "--audio=" + name, "-C", "aac"]
    except (OSError, RuntimeError, sp.SubprocessError) as err:
        raise ValueError(
            "Нет соединения с PipeWire. Проверь звук или выбери запись без звука."
        ) from err


def command(output, box, path, fps, audio, node="", shared=False):
    # wf-recorder 0.6 needs continuous capture (-D) on Niri even when
    # a static selection gets no damage events.
    args = [
        "wf-recorder",
        "-D",
        "-r",
        str(fps),
        "-o",
        output,
        "-g",
        str(box),
        "-f",
        str(path),
        "-y",
    ]
    if shared:
        args.append("--no-dmabuf")
    if node:
        args += ["-c", "h264_vaapi", "-d", node, "-b", "0"]
    else:
        args += [
            "-c",
            "libx264",
            "-x",
            "yuv420p",
            "-p",
            "preset=ultrafast",
            "-p",
            "crf=21",
            "-p",
            "threads=3",
        ]
    return args + audio


def verify(path, audio):
    if not path.is_file() or path.stat().st_size < 128:
        return False
    try:
        result = json.loads(
            e.run(
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "stream=codec_name,codec_type,width,height",
                "-of",
                "json",
                str(path),
                timeout=6,
            )
        )
        streams = result.get("streams", [])
        return any(
            s.get("codec_name") == "h264" and s.get("width", 0) and s.get("height", 0)
            for s in streams
        ) and (not audio or any(s.get("codec_type") == "audio" for s in streams))
    except (OSError, RuntimeError, sp.SubprocessError, ValueError):
        return False
