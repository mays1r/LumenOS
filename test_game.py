import unittest
from unittest.mock import patch

import engine
import game


class GameMode(unittest.TestCase):
    def test_default_on_ac_only(self):
        p = engine.resolve({})
        self.assertTrue(game.should_boost(p, False))
        self.assertFalse(game.should_boost(p, True))
        self.assertTrue(game.should_boost(p | {"game_battery": True}, True))
        self.assertFalse(game.should_boost(p | {"game_boost": False}, False))
        self.assertTrue(p["blur"] and p["animations"] and p["motion"])

    def test_release_signal_does_not_undo_manual_change(self):
        holder = game.Lease(None)
        holder.cookie = 72
        holder.changed("ProfileReleased", (99,))
        self.assertFalse(holder.cancelled)
        holder.changed("ProfileReleased", (72,))
        self.assertTrue(holder.cancelled)
        self.assertIsNone(holder.cookie)

    def test_notification_mode_is_independent(self):
        with patch.object(game.sp, "run") as run:
            game.quiet(True)
            game.quiet(False)
            self.assertEqual(
                [call.args[0] for call in run.call_args_list],
                [
                    ["makoctl", "mode", "-a", "lumen-game"],
                    ["makoctl", "mode", "-r", "lumen-game"],
                ],
            )
        config = dict(engine.design.templates(engine.resolve({})))["mako.conf"]
        self.assertIn("[mode=lumen-game urgency=normal]", config)
        self.assertIn("[mode=do-not-disturb]", config)
        self.assertNotIn("[mode=lumen-game urgency=critical]", config)
