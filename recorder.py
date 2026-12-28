"""Click-to-stop screen capture. Each run owns exactly one recorder child."""

import json
import os
import signal
import subprocess as sp
import sys
import tempfile
import threading
import time
from contextlib import suppress
from datetime import datetime
from pathlib import Path

import engine as e
import record_model as r
import session_state as session


def finish(proc, sig):
    if proc.poll() is not None:
        return
    proc.send_signal(sig)
    try:
        proc.wait(10)
    except sp.TimeoutExpired:
        proc.kill()
        proc.wait()


def select(stop):
    with sp.Popen(
        [
            "slurp",
            "-d",
            "-w",
            "2",
            "-c",
            "#9fe1ff",
            "-s",
            "#88d7ff16",
            "-b",
            "#0d122775",
        ],
        stdout=sp.PIPE,
        text=True,
    ) as proc:
        while proc.poll() is None:
            if stop.wait(0.12):
                finish(proc, signal.SIGTERM)
                return None
        if proc.returncode:
            return None
        return r.area(proc.stdout.read())


def label_title(box, codec, mode):
    audio = {"off": "Без звука", "mic": "Микрофон", "speaker": "Звук компьютера"}
    return f"{box.width} × {box.height}    ·    {codec}    ·    {audio[mode]}"


class Capture:
    def __init__(self, slot):
        self.slot = slot
        self.stop = threading.Event()
        self.started = None
        self.codec = ""
        self.description = ""

    def run(self, mode):
        p = e.read()
        if mode == "region":
            self.slot.publish(stage="select")
            selected = select(self.stop)
            if not selected:
                return
        else:
            selected = None
        self.slot.publish(stage="prepare")
        outputs = r.output_boxes()
        focused = ""
        if selected is None and len(outputs) > 1:
            focused = (json.loads(e.msg("-j", "focused-output")) or {}).get("name", "")
        name, box = r.choose(outputs, selected, focused)
        directory = r.folder()
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        mode_audio = p["record_audio"]
        audio = r.audio_input(mode_audio)
        node = r.device() if p["record_hardware"] else ""
        compat = r.needs_shm()
        attempts = [(node, compat)]
        if node:
            if not compat:
                attempts.append((node, True))
            attempts.append(("", True))
        elif not compat:
            attempts.append(("", True))
        with tempfile.TemporaryDirectory(dir=directory, prefix=".lumen-") as tmp:
            path = Path(tmp) / "video.mkv"
            for device, shared in attempts:
                if self.stop.is_set():
                    return
                if r.output_boxes().get(name) != outputs[name]:
                    raise ValueError("Экраны изменились. Выдели область заново.")
                args = r.command(
                    name, box, path, p["record_fps"], audio, device, shared
                )
                # Retry only on early setup failure. Never replace a running recording.
                self.codec = "Intel VA-API" if device else "H.264 · CPU"
                self.description = label_title(box, self.codec, mode_audio)
                code, elapsed, log = self.capture(args, path, box, compat)
                if "Invalid region" in log or f"selected region {box}\n" not in log:
                    if (
                        not compat
                        and "invalid version for global zwp_linux_dmabuf_v1" in log
                    ):
                        compat = True
                        continue
                    raise ValueError("Рекордер не подтвердил границы. Запись отменена.")
                if not self.stop.is_set() and elapsed < 2.5 and code:
                    continue
                self.slot.publish(stage="save")
                stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S-%f")
                if r.verify(path, audio):
                    file = directory / f"Lumen {stamp}.mkv"
                    path.rename(file)
                    session.notify(
                        "Запись сохранена" if not code else "Запись прервана", str(file)
                    )
                    return
                if path.is_file() and path.stat().st_size and elapsed > 2.5:
                    file = directory / f"Lumen {stamp}.part.mkv"
                    path.rename(file)
                    raise ValueError("Проверь неполную запись в " + str(file))
                if self.stop.is_set() and elapsed < 0.5:
                    return
                break
        raise RuntimeError(
            "Не удалось записать видео. Проверь свободное место, звук и доступ к экрану."
        )

    def capture(self, args, path, box, compat):
        spawn = sp.Popen
        if compat:
            from record_compat import launch

            spawn = launch
        path.unlink(missing_ok=True)
        with tempfile.TemporaryFile() as output:
            proc = spawn(args, stdout=sp.DEVNULL, stderr=output, stdin=sp.DEVNULL)
            start = time.monotonic()
            self.started = None
            try:
                while proc.poll() is None:
                    if self.stop.wait(0.15):
                        break
                    if self.started is None:
                        text = os.pread(output.fileno(), 16384, 0).decode(
                            errors="replace"
                        )
                        if "Invalid region" in text:
                            raise ValueError(
                                "Невозможно записать только выбранную часть экрана"
                            )
                        if f"selected region {box}\n" in text and path.exists():
                            self.started = start
                            self.slot.publish(
                                stage="active",
                                since=start,
                                codec=self.codec,
                                description=self.description,
                            )
                        elif time.monotonic() - start > 8:
                            raise RuntimeError(
                                "Нет видеокадров. Проверь доступ к записи экрана."
                            )
            finally:
                finish(proc, signal.SIGINT)
            return (
                proc.returncode,
                time.monotonic() - start,
                os.pread(output.fileno(), 16384, 0).decode(errors="replace"),
            )


def run(slot, mode):
    import gi

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import Gio, GLib, Gtk
    from gi.repository import GtkLayerShell as Layer

    recorder = Capture(slot)
    stop = recorder.stop.set
    slot.watch(stop)
    window = Gtk.Window()
    window.set_name("lumen-rec")
    window.set_visual(window.get_screen().get_rgba_visual())
    window.set_resizable(False)
    Layer.init_for_window(window)
    Layer.set_layer(window, Layer.Layer.OVERLAY)
    Layer.set_namespace(window, "lumen-record")
    Layer.set_keyboard_mode(window, Layer.KeyboardMode.NONE)
    Layer.set_exclusive_zone(window, 0)
    for edge in (Layer.Edge.TOP, Layer.Edge.RIGHT):
        Layer.set_anchor(window, edge, True)
        Layer.set_margin(window, edge, 12)
    button = Gtk.Button()
    button.set_can_focus(False)
    button.connect("clicked", lambda *_: stop())
    window.add(button)
    css = Gtk.CssProvider()
    css.load_from_data(b"""
        window#lumen-rec {background: transparent;}
        #lumen-rec button {background:#301c2a;color:#ffb6bb; border:1px solid #ff858f;
           border-radius:18px; padding:6px 14px; font:600 14px Inter;box-shadow:none;text-shadow:none;}
        #lumen-rec button:hover {background:#743044; color:white;}
    """)
    Gtk.StyleContext.add_provider_for_screen(
        window.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )

    def refresh():
        if recorder.started is not None:
            delta = int(time.monotonic() - recorder.started)
            message = f"●   {delta // 60:02}:{delta % 60:02}     ■   Стоп"
            button.set_label("Сохранение…" if recorder.stop.is_set() else message)
            button.set_tooltip_text(recorder.description)
            if not window.get_visible():
                window.show_all()
        return True

    with suppress(GLib.Error):
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        bus.signal_subscribe(
            "org.freedesktop.login1",
            "org.freedesktop.login1.Manager",
            "PrepareForSleep",
            "/org/freedesktop/login1",
            None,
            Gio.DBusSignalFlags.NONE,
            lambda *args: stop() if args[5].unpack()[0] else None,
        )

    def work():
        try:
            recorder.run(mode)
        except (OSError, RuntimeError, ValueError, KeyError, sp.SubprocessError) as err:
            print(err, file=sys.stderr)
            session.notify("Запись экрана", str(err))
        finally:
            GLib.idle_add(Gtk.main_quit)

    thread = threading.Thread(target=work)
    thread.start()
    GLib.timeout_add(350, refresh)
    try:
        Gtk.main()
    finally:
        stop()
        thread.join()


def main(mode):
    if mode not in ("toggle", "region", "screen", "stop"):
        raise ValueError("Неизвестный режим записи")
    if mode == "stop":
        session.request_stop("record")
        return
    with session.Slot("record") as slot:
        if not slot.owner:
            if mode == "toggle":
                session.request_stop("record")
            else:
                session.notify("Запись уже идёт", "Нажми «Стоп» для сохранения")
            return
        os.umask(0o077)
        run(slot, "region" if mode == "toggle" else mode)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "toggle")
