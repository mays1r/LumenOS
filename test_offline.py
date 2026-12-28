"""Regression tests for the local Calamares profile. No real disks or accounts."""

import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from live.lumenboot import main as lumenboot

try:
    from live import offline
except ModuleNotFoundError as exc:
    if exc.name != "yaml":
        raise
    offline = None


ROOT = Path(__file__).resolve().parent
PASSWD = """root:x:0:0:root:/root:/bin/bash
dbus:x:81:81:System Bus:/:/usr/bin/nologin
liveuser:x:1000:1000:Test:/home/liveuser:/bin/bash
nobody:x:65534:65534:Nobody:/:/usr/bin/nologin
"""
GROUP = """root:x:0:
dbus:x:81:
wheel:x:998:liveuser
liveuser:x:1000:
audio:x:9988:dbus,liveuser
"""


def modules():
    return {
        "welcome": {
            "geoip": {"url": "https://example.invalid/"},
            "requirements": {"required": ["internet"]},
        },
        "partition": {
            "initialPartitioningChoice": "erase",
            "bootloaderOverrides": [{"name": "limine"}],
        },
        "users": {
            "doAutologin": True,
            "defaultGroups": ["wheel", "nopasswdlogin", {"name": "nopasswdlogin"}],
            "user": {"forbidden_names": ["root"]},
        },
        "displaymanager": {"displaymanagers": ["plasmalogin", "sddm"]},
        "bootloader": {"efiBootLoaderVar": "other", "efiBootLoader": "limine"},
        "grubcfg": {"defaults": {}},
    }


@unittest.skipIf(offline is None, "Install python-yaml to test installer profiles")
class LocalProfile(unittest.TestCase):
    def test_no_live_account_or_password(self):
        result = offline.accounts(PASSWD, GROUP)
        for data in result.values():
            self.assertNotIn("liveuser", data)
            self.assertTrue(data.endswith("\n"))
        self.assertIn("audio:x:9988:dbus\n", result["group"])
        self.assertIn("wheel:!::\n", result["gshadow"])
        for line in result["shadow"].splitlines():
            fields = line.split(":")
            self.assertEqual(len(fields), 9)
            self.assertEqual(fields[1], "!")
        self.assertEqual(len(result["passwd"].splitlines()), 3)

    def test_reject_unknown_accounts(self):
        for value in (
            PASSWD + "second:x:0:0:Other:/root:/bin/bash\n",
            PASSWD + "test:x:1001:1001:Test:/home/test:/bin/bash\n",
            PASSWD.replace("root:x:0", "root:x:99"),
            PASSWD.replace("liveuser:x:1000", "someone:x:1000"),
            PASSWD + "root:x:0:0:root:/root:/bin/bash\n",
            PASSWD + "invalid\n",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                offline.accounts(value, GROUP)

    def test_no_pacstrap_or_network(self):
        data = offline.compose(modules())
        settings = data["settings.conf"]
        self.assertNotIn("https://", json.dumps(data))
        self.assertNotIn("internet", json.dumps(data))
        self.assertNotIn("pacstrap", json.dumps(data))
        self.assertTrue(settings["prompt-install"])
        self.assertFalse(settings["disable-cancel"])
        self.assertEqual(settings["sequence"][0]["show"][-1], "summary")
        self.assertEqual(
            data["modules/lumen-partition-local.conf"]["initialPartitioningChoice"],
            "none",
        )
        self.assertEqual(
            data["modules/lumen-users-local.conf"]["defaultGroups"], ["wheel"]
        )
        self.assertFalse(data["modules/lumen-users-local.conf"]["doAutologin"])
        self.assertEqual(
            data["modules/lumen-displaymanager-local.conf"]["displaymanagers"], ["sddm"]
        )
        self.assertNotIn(
            "efiBootLoaderVar", data["modules/lumen-bootloader-local.conf"]
        )
        self.assertEqual(
            data["modules/lumen-bootloader-local.conf"]["efiBootLoader"], "grub"
        )

    def test_includes_only_exact_image(self):
        data = offline.compose(modules())
        (source,) = data["modules/lumen-unpackfs-local.conf"]["unpack"]
        self.assertEqual(
            source["source"], "/run/archiso/bootmnt/arch/x86_64/airootfs.sfs"
        )
        self.assertEqual(source["sourcefs"], "squashfs")
        for required in (
            "/root/*",
            "/home/*",
            "/etc/passwd*",
            "/etc/shadow*",
            "/etc/sudoers.d/*",
            "/etc/polkit-1/rules.d/*",
            "/etc/systemd/system/*",
            "/etc/mkinitcpio.conf.d/archiso.conf",
            "/etc/pacman.d/gnupg",
            "/etc/plasmalogin.conf*",
            "/etc/lumen-live",
            "/usr/share/wayland-sessions/lumenos.desktop",
        ):
            self.assertIn(required, source["exclude"])

    def test_stage_order(self):
        data = offline.compose(modules())
        settings = data["settings.conf"]
        sequence = settings["sequence"][1]["exec"]
        required = [
            "partition@local",
            "mount",
            "shellprocess@empty",
            "unpackfs@local",
            "shellprocess@seed",
            "users@local",
            "fstab",
            "initcpio",
            "displaymanager@local",
            "lumenboot",
            "grubcfg@local",
            "shellprocess@desktop",
            "bootloader@local",
            "shellprocess@check",
            "umount",
        ]
        self.assertEqual([x for x in sequence if x in required], required)
        by_name = {
            item["module"] + "@" + item["id"]: item["config"]
            for item in settings["instances"]
        }
        for section in settings["sequence"]:
            for step in next(iter(section.values())):
                if "@" in step:
                    self.assertIn("modules/" + by_name[step], data)
        for phase in ("empty", "seed", "desktop", "check"):
            cmd = data[f"modules/lumen-shellprocess-{phase}.conf"]
            self.assertTrue(cmd["dontChroot"])
            self.assertEqual(
                cmd["script"],
                ["/usr/local/lib/lumen-live/local-target " + phase + ' "${ROOT}"'],
            )

    def test_bootloader_choice_and_efi_layout(self):
        config = offline.compose(modules())
        partition = config["modules/lumen-partition-local.conf"]
        self.assertEqual(partition["efiSystemPartition"], "/boot")
        self.assertEqual(partition["efiSystemPartitionSize"], "2048M")
        self.assertNotIn("bootloaderOverrides", partition)
        grub = config["modules/lumen-grubcfg-local.conf"]
        self.assertTrue(grub["always_use_defaults"])
        self.assertEqual(
            grub["defaults"]["GRUB_TOP_LEVEL"], "/boot/vmlinuz-linux-cachyos"
        )
        self.assertEqual(
            grub["defaults"]["GRUB_THEME"], "/boot/grub/themes/lumen/theme.txt"
        )
        self.assertIn("/usr/lib/calamares/modules/lumenboot", offline.EXCLUDES)
        engine = Mock()
        with patch.dict("sys.modules", {"libcalamares": engine}):
            self.assertIsNone(lumenboot.run())
        engine.globalstorage.insert.assert_called_once_with(
            "packagechooser_bootloader", "grub"
        )

    def test_media_and_file_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "airootfs.sfs"
            file.write_bytes(b"verified")
            file.with_suffix(".sha512").write_text(
                hashlib.sha512(file.read_bytes()).hexdigest() + "  airootfs.sfs\n"
            )
            progress = []
            offline.verify(file, progress.append)
            self.assertEqual(progress[-1], 100)
            self.assertEqual(progress, sorted(set(progress)))
            file.write_bytes(b"bad")
            progress.clear()
            with self.assertRaises(ValueError):
                offline.verify(file, progress.append)
            self.assertNotIn(100, progress)
            file.write_bytes(b"")
            with self.assertRaises(ValueError):
                offline.verify(file)
            file = Path(directory) / "shadow"
            offline.write_file(file, "root:!:::::::\n", 0o600)
            self.assertEqual(file.stat().st_mode & 0o777, 0o600)

    def test_host_launch_is_refused(self):
        with (
            patch.object(os, "geteuid", return_value=1000),
            self.assertRaises(SystemExit),
        ):
            offline.main()
        proc = subprocess.run(
            ["/bin/bash", str(ROOT / "live/local-target"), "empty", "/"],
            check=False,
            capture_output=True,
        )
        self.assertNotEqual(proc.returncode, 0)
