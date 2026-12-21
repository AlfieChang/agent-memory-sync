import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).with_name("memory.py").resolve()


class SyncTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.remote = self.root / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.remote], check=True)
        self.cli("a", "init", "a", self.remote)

    def cli(self, device, *args, fail=False):
        env = dict(os.environ, AGENT_MEMORY_HOME=str(self.root / device), PYTHONUTF8="1")
        p = subprocess.run([sys.executable, CLI, *args], env=env, capture_output=True,
                           encoding="utf-8", timeout=40)
        self.assertEqual(p.returncode == 0, not fail, p.stderr)
        return p.stdout

    def view(self, device):
        return (self.root / device / "CURRENT.md").read_text(encoding="utf-8")

    def test_parallel_notes(self):
        for device in "abc":
            if device != "a":
                self.cli(device, "init", device, self.remote)
            self.cli(device, "add", "项目", "方案 " + device)
            self.cli(device, "sync")
        self.cli("a", "sync")
        self.assertIn("CONFLICT", self.view("a"))
        self.cli("a", "add", "项目", "覆盖", fail=True)
        self.cli("a", "resolve", "项目", "已确认")
        self.cli("a", "sync")
        for device in "bc":
            self.cli(device, "sync")
            self.assertEqual(self.view("a"), self.view(device))
            self.assertIn("已确认", self.view(device))
            self.assertNotIn("CONFLICT", self.view(device))
        self.assertEqual(len(json.loads(self.cli("b", "history", "项目"))), 4)

    def test_reconnect(self):
        self.cli("a", "add", "demo", "one")
        other = self.remote.rename(self.root / "offline")
        self.cli("a", "sync", fail=True)
        self.assertIn("pending: 1", self.cli("a", "status"))
        other.rename(self.remote)
        self.cli("a", "sync")
        self.cli("a", "add", "demo", "two")
        self.cli("a", "sync")
        self.assertNotIn("> one", self.view("a"))
        self.assertIn("> two", self.view("a"))
        self.assertIn("pending: 0", self.cli("a", "sync"))

    def test_guardrails(self):
        self.cli("a", "add", "demo", "token=fake", fail=True)
        self.cli("a", "init", "b", self.remote, fail=True)
        self.cli("b", "init", "b", "https://example.invalid/test.git", fail=True)
        self.assertIn("pending: 0", self.cli("a", "status"))

    def test_foreign_repository(self):
        git = ["git", "--git-dir", self.remote]
        tree = subprocess.check_output([*git, "mktree"], input=b"").decode().strip()
        commit = subprocess.check_output([*git, "-c", "user.name=Test", "-c",
            "user.email=test@example.invalid", "commit-tree", tree, "-m", "foreign"]).decode().strip()
        subprocess.run([*git, "update-ref", "refs/heads/main", commit], check=True)
        self.cli("a", "add", "demo", "draft")
        self.cli("a", "sync", fail=True)
        self.assertIn("pending: 1", self.cli("a", "status"))


if __name__ == "__main__":
    unittest.main()
