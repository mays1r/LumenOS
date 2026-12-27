"""Exercise task sampling, stale PIDs, and Niri event handling without a display."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import activity_model as m


def stat(pid, name="a b) c", started=120, user=12, system=6):
    fields = ["S"] + [0] * 21
    fields[11:13] = [user, system]
    fields[19] = started
    fields[21] = 100
    return f"{pid} ({name}) " + " ".join(map(str, fields))


class ActivityTests(unittest.TestCase):
    def test_task(self):
        item = m.process_stat(stat(12), 4096)
        self.assertEqual(item, m.Process(12, "a b) c", 120, 18, 409600))
        self.assertEqual(m.clean(" A\n\x00B\u202e "), "A B")
        self.assertEqual(m.percent(0.25), "25,0 %")
        self.assertEqual(m.size(None), "—")
        self.assertEqual(m.size(2**30), "1,0 ГиБ")

    def test_races_and_owners(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for pid, line in (
                (77, stat(77)),
                (78, stat(79)),
                (80, "unexpected"),
                (81, ""),
            ):
                p = root / str(pid)
                p.mkdir()
                if line:
                    (p / "stat").write_text(line)
            self.assertEqual(list(m.processes(root)), [77])
            with patch("activity_model.os.getuid", return_value=os.getuid() + 1):
                self.assertEqual(m.processes(root), {})

    def test_ticks(self):
        old = {1: m.process_stat(stat(1), 4096)}
        new = {1: m.process_stat(stat(1, user=32), 4096)}
        self.assertEqual(m.cpu_shares(old, new, 100), {1: 0.2})
        self.assertEqual(m.cpu_shares(new, old, 100), {})
        self.assertEqual(m.cpu_shares(old, new, 0), {})
        new[1] = m.process_stat(stat(1, started=240, user=42), 4096)
        self.assertEqual(m.cpu_shares(old, new, 100), {})

    def test_stream(self):
        seen = {}
        window = {"id": 9, "app_id": "kitty", "title": "My work", "pid": 834}
        self.assertTrue(
            m.update(
                seen,
                {
                    "WindowsChanged": {
                        "windows": [window, {"id": 1, "app_id": "lumen-monitor"}]
                    }
                },
            )
        )
        self.assertEqual(list(seen), [9])
        self.assertFalse(m.update(seen, {"WindowOpenedOrChanged": {"window": window}}))
        self.assertTrue(
            m.update(
                seen, {"WindowOpenedOrChanged": {"window": window | {"title": "New"}}}
            )
        )
        self.assertEqual(seen[9].title, "New")
        self.assertEqual(
            m.command(seen[9], "close-window"),
            ["niri", "msg", "action", "close-window", "--id", "9"],
        )
        self.assertTrue(m.update(seen, {"WindowClosed": {"id": 9}}))
        self.assertFalse(seen)

    def test_untrusted_titles_never_form_commands(self):
        for value in (None, True, -1, 2**64, "--help", []):
            self.assertIsNone(m.normalize({"id": value}))
        item = m.normalize({"id": 4, "title": "echo BAD", "pid": -5})
        self.assertIsNone(item.pid)
        self.assertNotIn(item.title, m.command(item, "focus-window"))
        with self.assertRaises(ValueError):
            m.command(item, "quit")
