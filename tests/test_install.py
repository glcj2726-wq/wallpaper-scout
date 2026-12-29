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
        report = self.run_installer(self.home, ok=False)
        self.assertIn("~/.local/bin/wallpaper-scout", report)
        self.assertNotIn(str(self.home), report)

    def run_installer(self, *bins, ok=True):
        env = dict(os.environ, HOME=str(self.home), CODEX_HOME=str(self.codex),
                   PATH=os.pathsep.join(map(str, bins)))
        result = subprocess.run([sys.executable, "-B", str(ROOT / "install.py")],
                                env=env, cwd=self.home, capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def python_bin(self):
        folder = self.home / "python bin"
        folder.mkdir()
        (folder / "python3").symlink_to(sys.executable)
        return folder

    def test_installer_checks_link_without_path_and_shows_fix(self):
        runtime = self.python_bin()
        report = self.run_installer(runtime)
        self.assertIn("CLI 离线检查通过", report)
        self.assertIn("未找到 FFmpeg", report)
        self.assertIn('export PATH="$HOME/.local/bin:$PATH"', report)
        self.assertNotIn(str(self.home), report)
        again = self.run_installer(self.command.parent, runtime)
        self.assertIn("CLI 离线检查通过", again)
        self.assertNotIn("export PATH", again)

    def test_installer_does_not_run_shadowing_command(self):
        runtime = self.python_bin()
        shadow = runtime / self.command.name
        shadow.write_text("#!/bin/sh\necho ran > shadow-ran\nexit 1\n")
        shadow.chmod(0o755)
        report = self.run_installer(runtime, self.command.parent)
        self.assertIn("另一个同名程序", report)
        self.assertIn("export PATH", report)
        self.assertFalse((self.home / "shadow-ran").exists())

    def test_unusable_interpreter_reports_failed_check(self):
        report = self.run_installer(self.home, ok=False)
        self.assertIn("离线检查失败", report)
        self.assertNotIn("离线检查通过", report)
        self.assertTrue(self.command.is_symlink())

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
