"""No desktop, camera or microphone is needed for these checks."""

import os
import socket
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine as e
import record_compat
import record_model as r
import session_state


class ScreenCapture(unittest.TestCase):
    def test_bounds_and_negative_coordinates(self):
        outputs = {
            "HDMI-A-1": r.Box(-1920, 0, 1920, 1080),
            "eDP-1": r.Box(0, 0, 1536, 864),
        }
        rect = r.area("-100,1 99x81")
        self.assertEqual(str(rect), "-100,1 98x80")
        self.assertEqual(r.choose(outputs, rect), ("HDMI-A-1", rect))
        self.assertEqual(r.choose(outputs, focused="eDP-1")[0], "eDP-1")
        for wrong in [r.area("-10,0 50x90"), r.area("0,800 200x100"), None]:
            with self.assertRaises(ValueError):
                r.choose(outputs, wrong)
        for value in ("", "0,0 12x10", "50,50 -100x-80", "0,0 99x81 -a"):
            with self.assertRaises(ValueError):
                r.area(value)

    def test_profiles_and_audio(self):
        self.assertEqual(e.resolve({})["record_audio"], "off")
        for bad in (
            {"record_audio": "all"},
            {"record_fps": 120},
            {"record_hardware": 1},
        ):
            with self.assertRaises(ValueError):
                e.resolve(bad)
        with patch.object(
            e,
            "run",
            side_effect=[
                "output",
                "1\toutput.monitor\tPulseAudio",
                "mic",
                "2\tmic\tPulseAudio",
            ],
        ) as run:
            self.assertFalse(r.audio_input("off"))
            run.assert_not_called()
            self.assertIn("--audio=output.monitor", r.audio_input("speaker"))
            self.assertIn("--audio=mic", r.audio_input("mic"))
        with (
            patch.object(e, "run", return_value="sink.monitor"),
            self.assertRaises(ValueError),
        ):
            r.audio_input("mic")

    def test_only_encoder_capable_intel_devices(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for i, vendor in ((128, "0x10de"), (129, "0x8086")):
                folder = root / f"renderD{i}" / "device"
                folder.mkdir(parents=True)
                (folder / "vendor").write_text(vendor)
                (root / "dev").mkdir(exist_ok=True)
                (root / "dev" / f"renderD{i}").touch()
            with patch.object(
                e, "run", return_value="VAProfileH264High : VAEntrypointVLD"
            ):
                self.assertFalse(r.device(root, root / "dev"))
            with patch.object(
                e, "run", return_value="VAProfileH264Main  : VAEntrypointEncSlice"
            ):
                node = r.device(root, root / "dev")
                self.assertEqual(Path(node).name, "renderD129")
                args = r.command("eDP-1", r.Box(0, 0, 120, 80), "a b.mkv", 30, [], node)
                self.assertIn("h264_vaapi", args)
                self.assertIn(node, args)
                self.assertIn("a b.mkv", args)
                self.assertNotIn("--no-dmabuf", args)
                self.assertNotIn("-a", args)

    def test_old_global_only(self):
        def message(version):
            return struct.pack(
                "=IIII20sI", 2, 40 << 16, 42, 20, b"zwp_linux_dmabuf_v1\0", version
            )

        pending = bytearray(message(3)[:25])
        self.assertFalse(record_compat.globals_for_shm(pending))
        pending.extend(message(3)[25:] + message(4))
        self.assertEqual(record_compat.globals_for_shm(pending), message(4))
        self.assertFalse(pending)
        with self.assertRaises(ValueError):
            record_compat.globals_for_shm(bytearray(b"\0" * 8))

    def test_session_owner_and_stop(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            socket.socket(socket.AF_UNIX) as niri,
        ):
            path = folder + "/niri.sock"
            niri.bind(path)
            niri.listen()
            with patch.dict(os.environ, NIRI_SOCKET=path, XDG_RUNTIME_DIR=folder):
                with session_state.Slot("record") as first:
                    first.publish(stage="test")
                    with session_state.Slot("record") as second:
                        self.assertFalse(second.owner)
                        self.assertTrue(session_state.request_stop("record"))
                    self.assertEqual(first.command.recv(10), b"stop")
                    self.assertEqual(session_state.state("record"), {"stage": "test"})
                self.assertFalse(session_state.state("record"))
                self.assertFalse(session_state.request_stop("record"))
                first.status.write_text('{"stale":true}')
                self.assertFalse(session_state.state("record"))
