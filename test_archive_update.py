"""Exercise archive updates against a disposable local main branch."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import archive_update


@unittest.skipUnless(shutil.which("git"), "Git required")
class ArchiveUpdate(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.main = Path(root.name) / "official"
        self.archive = Path(root.name) / "Моя папка"
        self.main.mkdir()
        env = patch.dict(
            os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        )
        env.start()
        self.addCleanup(env.stop)
        origin = patch.object(archive_update, "ORIGIN", self.main.as_uri())
        origin.start()
        self.addCleanup(origin.stop)
        (self.main / "session").mkdir()
        (self.main / "session/packages.txt").write_text("niri\n")
        (self.main / "start").write_text("#!/bin/sh\n")
        (self.main / "start").chmod(0o755)
        (self.main / ".gitignore").write_text("__pycache__/\n")
        self.git(self.main, "init", "-b", "main")
        self.git(self.main, "add", ".")
        self.git(self.main, "commit", "-m", "old")
        self.old = self.git(self.main, "rev-parse", "HEAD")
        shutil.copytree(self.main, self.archive, ignore=shutil.ignore_patterns(".git"))
        (self.main / "session/packages.txt").write_text("niri\nwaybar\n")
        (self.main / "theme").write_text("new")
        self.git(self.main, "add", ".")
        self.git(self.main, "commit", "-m", "new")

    @staticmethod
    def git(folder, *args):
        return subprocess.run(
            [
                "git",
                "-C",
                folder,
                "-c",
                "user.email=test@example.org",
                "-c",
                "user.name=Test",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def test_clean_archive_keeps_files_and_joins_main(self):
        cache = self.archive / "__pycache__/cache"
        cache.parent.mkdir()
        cache.write_text("local")
        start = self.archive / "start"
        before = start.stat()
        self.assertEqual(archive_update.attach(self.archive), self.old)
        self.assertEqual(self.git(self.archive, "rev-parse", "HEAD"), self.old)
        self.assertEqual(self.git(self.archive, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.archive, "branch", "--show-current"), "main")
        self.assertEqual(
            self.git(self.archive, "remote", "get-url", "origin"), self.main.as_uri()
        )
        self.assertEqual(start.stat().st_ino, before.st_ino)
        self.assertFalse((self.archive / "theme").exists())
        self.git(self.archive, "merge", "--ff-only", "origin/main")
        self.assertEqual((self.archive / "theme").read_text(), "new")
        self.assertEqual(cache.read_text(), "local")

    def test_unchanged_files_are_required(self):
        path = self.archive / "start"
        path.write_text("mine")
        with self.assertRaises(ValueError):
            archive_update.attach(self.archive)
        self.assertEqual(path.read_text(), "mine")
        self.assertFalse((self.archive / ".git").exists())

    def test_refuses_untracked_and_existing_metadata(self):
        path = self.archive / "theme"
        path.write_text("my theme")
        with self.assertRaises(ValueError):
            archive_update.attach(self.archive)
        self.assertEqual(path.read_text(), "my theme")
        self.assertFalse((self.archive / ".git").exists())
        path.unlink()
        (self.archive / ".git").symlink_to(self.main / ".git")
        with self.assertRaises(ValueError):
            archive_update.attach(self.archive)
        self.assertTrue((self.archive / ".git").is_symlink())

    def test_live_and_modified_modes(self):
        (self.archive / "start").chmod(0o644)
        with self.assertRaises(ValueError):
            archive_update.attach(self.archive)
        self.assertFalse((self.archive / ".git").exists())
        self.assertEqual((self.archive / "start").stat().st_mode & 0o777, 0o644)
        result = subprocess.run(
            ["python3", "-I", archive_update.__file__],
            env={**os.environ, "LUMEN_LIVE": "1"},
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("установленной системе", result.stderr)
