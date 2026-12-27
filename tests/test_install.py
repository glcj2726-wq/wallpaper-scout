"""Check the installer using a temporary home. No installed skill is touched."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from install import install


@unittest.skipUnless(os.name == "posix", "The local installer uses a POSIX executable link")
class LocalInstall(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="Wallpaper Scout install ")
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.codex = self.home / "custom codex"
        self.dest = self.codex / "skills" / "wallpaper-scout"
        self.command = self.home / ".local" / "bin" / "wallpaper-scout"

    def setup_local(self):
        return install(ROOT / "skills" / "wallpaper-scout", self.home, self.codex)

    def test_repeat_and_execute(self):
        self.assertEqual(self.setup_local(), (self.dest, self.command))
        inode = self.command.lstat().st_ino
        self.setup_local()
        self.assertEqual(self.command.lstat().st_ino, inode)
        self.assertTrue(self.command.samefile(self.dest / "scripts" / "wallpaper-scout.py"))
        result = subprocess.check_output([str(self.command), "doctor", "--json"],
                                         cwd=self.home, text=True)
        self.assertIs(json.loads(result)["online"], False)

    def test_occupied_command(self):
        self.command.parent.mkdir(parents=True)
        self.command.write_text("other program")
        with self.assertRaises(ValueError):
            self.setup_local()
        self.assertEqual(self.command.read_text(), "other program")
        self.assertFalse(self.dest.exists())

    def test_edited_skill(self):
        self.setup_local()
        policy = self.dest / "SKILL.md"
        policy.write_text("my edits")
        with self.assertRaises(ValueError):
            self.setup_local()
        self.assertEqual(policy.read_text(), "my edits")

    def test_link_failure_rolls_back_new_copy(self):
        with patch.object(Path, "symlink_to", side_effect=OSError("test")):
            with self.assertRaises(OSError):
                self.setup_local()
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.command.is_symlink())
