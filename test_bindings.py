import re
import unittest
from unittest.mock import patch

import bindings as b
import engine as e


class Hotkeys(unittest.TestCase):
    def test_pixel_keys_stay_default(self):
        self.assertGreaterEqual(len(b.actions()), 129)
        self.assertEqual(b.validate({}), {})
        profile = e.resolve({})
        kdl = e.kdl(profile)
        for stock in b.actions():
            self.assertEqual(
                len(re.findall(r"^    " + re.escape(stock) + " ", kdl, re.MULTILINE)),
                1,
                stock,
            )
        self.assertIn("Mod+G repeat=false", kdl)
        self.assertIn("Mod+Shift+R repeat=false", kdl)

    def test_swap_disable_and_reset(self):
        changes, previous = b.assign({}, "Mod+T", "Mod+B")
        self.assertEqual(previous, "Mod+B")
        self.assertEqual(changes, {"Mod+B": "Mod+T", "Mod+T": "Mod+B"})
        kdl = e.kdl(e.resolve({"keybindings": changes}))
        self.assertRegex(kdl, r'Mod\+B .*"Терминал"')
        self.assertRegex(kdl, r'Mod\+T .*"Браузер"')
        self.assertEqual(b.assign(changes, "Mod+B", "Mod+B")[0], {})
        disabled = b.assign({}, "Mod+Alt+1", "")[0]
        profile = e.resolve({"keybindings": disabled})
        self.assertNotIn("Mod+Alt+1 ", e.kdl(profile))
        self.assertIn(
            "Отключено", e.pin_modules(profile)[0]["custom/pin1"]["tooltip-format"]
        )

    def test_conflicts_and_bad_tokens(self):
        for bad in (
            "Ctrl+Mod+1",
            "Mod+I",
            "Mod+Escape",
            "mod+I",
            "XF86AudioPlay",
            "A",
            "Shift+Return",
            "Mod+Ctrl+Ctrl+R",
            "Mod+B { quit; }",
            "Ctrl+Alt+F2",
            None,
            1,
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                e.resolve({"keybindings": {"Mod+B": bad}})
        for key in ("Mod+I", "Mod+Escape", "not-a-command", "XF86AudioPlay"):
            with self.assertRaises(ValueError):
                b.assign({}, key, "Ctrl+F12")

    def test_derived_names_and_order(self):
        with patch.object(e, "hardware", return_value=("Intel", ["card0"])):
            p = e.resolve(
                {
                    "keybindings": {
                        "Mod+Space": "Shift+Ctrl+F10",
                        "Mod+A": "Mod+BackSpace",
                    }
                }
            )
        self.assertEqual(b.hint(p, "Mod+Space"), "Ctrl + Shift + F10")
        self.assertIn(
            "Ctrl + Shift + F10", e.waybar(p)["custom/search"]["tooltip-format"]
        )
        self.assertIn("Win + Backspace", e.waybar(p)["custom/quick"]["tooltip-format"])
        self.assertIn("Ctrl+Shift+F10 repeat=false", e.kdl(p))
