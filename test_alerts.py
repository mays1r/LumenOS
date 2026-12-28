"""Inbox tests never contact the desktop's real notification service."""

import json
import os
import unittest
from unittest.mock import patch

from PyQt6 import QtWidgets as W

import alerts
import design
import engine

ACTIVE = {
    "id": 14,
    "app_name": "Таймер",
    "summary": "Готово",
    "body": "Пора <b>отдохнуть</b> &amp; размяться.",
}


class Messages(unittest.TestCase):
    def test_config(self):
        old = engine.resolve({"theme": "tide"})
        default = dict(design.templates(old))["mako.conf"]
        for line in (
            "anchor=top-right",
            "max-visible=3",
            "max-history=10",
            "default-timeout=5000",
        ):
            self.assertIn(line, default.splitlines())
        self.assertIn("[urgency=critical]\ndefault-timeout=0", default)
        self.assertIn("[mode=do-not-disturb]\ninvisible=1", default)
        p = engine.resolve(
            {
                "notify_history": 0,
                "notify_seconds": 21,
                "notify_visible": 2,
                "notify_position": "bottom-left",
            }
        )
        data = dict(design.templates(p))["mako.conf"]
        for line in (
            "anchor=bottom-left",
            "max-visible=2",
            "max-history=0",
            "default-timeout=21000",
        ):
            self.assertIn(line, data.splitlines())
        self.assertNotIn("@NOTIFY", data)
        self.assertIn(
            'Mod+Shift+M repeat=false hotkey-overlay-title="Уведомления"', engine.kdl(p)
        )

    def test_profile_validation(self):
        for key, bad in [
            ("notify_history", -1),
            ("notify_history", 51),
            ("notify_history", False),
            ("notify_visible", 7),
            ("notify_seconds", 0),
            ("notify_seconds", 61),
            ("notify_position", "bottom-middle"),
            ("notify_position", "top-right\nexec=test"),
        ]:
            with self.subTest(key=key, bad=bad), self.assertRaises(ValueError):
                engine.resolve({key: bad})

    def test_bad_replies(self):
        for sample in (None, "", "{}", "1", "null", "{oops"):
            self.assertIsNone(alerts.decode(sample))
        invalid = [{"id": n} for n in (False, -1, "13", "1 -a", 0, 2**32)]
        self.assertEqual([], alerts.decode(json.dumps(invalid + [1, None])))
        self.assertEqual(len(alerts.decode(json.dumps([ACTIVE] * 1000))), 100)

    def test_plain_text(self):
        data = alerts.decode(json.dumps([ACTIVE]))
        self.assertEqual(
            data, [(14, "Таймер", "Готово", "Пора отдохнуть & размяться.")]
        )
        self.assertEqual(alerts.text("а   \nб\u202e", 20), "а б")
        self.assertEqual(len(alerts.text(2000 * "a", 20)), 20)


class InboxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"):
            cls.app = W.QApplication.instance() or W.QApplication([])

    def setUp(self):
        self.commands = []
        self.results = {
            "mode": "default",
            "list": json.dumps([ACTIVE]),
            "history": json.dumps([ACTIVE | {"id": 10}]),
        }
        self.jobs = patch.object(alerts.Jobs, "run", side_effect=self.fake)
        self.jobs.start()
        self.addCleanup(self.jobs.stop)
        bus = patch.object(alerts.DB, "QDBusConnection")
        bus.start()
        self.addCleanup(bus.stop)
        self.inbox = alerts.Inbox()
        self.inbox.show()
        self.addCleanup(self.inbox.close)

    def fake(self, args, done, **kwargs):
        self.commands.append(args)
        done(self.results.get(args[1], ""))

    def test_dismiss_visible_only(self):
        self.assertEqual(self.inbox.items.count(), 2)
        self.inbox.dismiss.click()
        self.assertIn(["makoctl", "dismiss", "-n", "14"], self.commands)
        self.inbox.items.setCurrentRow(1)
        self.assertFalse(self.inbox.dismiss.isEnabled())
        self.inbox.dismiss_one()
        self.assertNotIn(["makoctl", "dismiss", "-n", "10"], self.commands)
        self.inbox.restore.click()
        self.assertIn(["makoctl", "restore"], self.commands)
        self.inbox.dismiss_all.click()
        self.assertIn(["makoctl", "dismiss", "-a"], self.commands)

    def test_quiet_and_history(self):
        self.results.update(mode="default\ndo-not-disturb", list="[]")
        self.inbox.quiet.click()
        self.assertIn(["makoctl", "mode", "-t", "do-not-disturb"], self.commands)
        self.assertTrue(self.inbox.quiet.isChecked())
        self.assertTrue(self.inbox.restore.isEnabled())
        self.assertFalse(self.inbox.dismiss_all.isEnabled())
        self.assertFalse(self.inbox.dismiss.isEnabled())

    def test_hidden_page_drops_text(self):
        self.inbox.changed("fr.emersion.Mako", {}, ["Notifications"])
        self.assertTrue(self.inbox.refresh.isActive())
        self.inbox.hide()
        self.assertEqual(self.inbox.items.count(), 0)
        self.assertFalse(self.inbox.refresh.isActive())
        count = len(self.commands)
        self.inbox.changed("fr.emersion.Mako", {}, ["Notifications"])
        self.inbox.read()
        self.assertEqual(len(self.commands), count)

    def test_unavailable_service(self):
        self.results.update(history=None)
        self.inbox.read()
        self.assertEqual(self.inbox.items.count(), 0)
        self.assertFalse(self.inbox.restore.isEnabled())
        self.assertFalse(self.inbox.quiet.isEnabled())
        self.assertIn("недоступна", self.inbox.status.text())

    def test_multiple_changes_get_single_follow_up(self):
        callbacks = []
        with patch.object(
            alerts.Jobs,
            "run",
            side_effect=lambda args, cb, **kwargs: callbacks.append((args, cb)),
        ):
            self.inbox.read()
            self.inbox.read()
            self.inbox.changed("fr.emersion.Mako", {}, ["Notifications"])
            self.assertEqual(len(callbacks), 3)
            for args, cb in callbacks[::-1]:
                cb(self.results[args[1]])
            self.assertTrue(self.inbox.refresh.isActive())
            self.assertEqual(len(callbacks), 3)
