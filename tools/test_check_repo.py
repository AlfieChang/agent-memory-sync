"""Offline checks for the release boundary. Only use throwaway repositories."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.check_repo import check_file, verify_ignore, verify_tree


class ReleaseBoundary(unittest.TestCase):
    def test_rejects_privacy_markers(self):
        for data in (
            b"ghp_" + b"x"*36,
            b"token=" + b"z"*28,
            b"https://account" + b":value@invalid.test",
            b"file " + b"/home" + b"/example/work",
            b"session " + b"192." + b"168.0.7",
            b"-----BEGIN " + b"PRIVATE KEY-----",
        ):
            with self.subTest(label=data[:3]):
                self.assertTrue(check_file("README.md", "100644", data))

    def test_rejects_links_binary_and_surplus(self):
        self.assertTrue(check_file("README.md", "120000", b"link"))
        self.assertTrue(check_file("README.md", "100644", b"\0"))
        self.assertTrue(check_file("secrets.local", "100644", b"private"))
        self.assertFalse(check_file("README.md", "100644", b"public"))

    def test_ignore_uses_snapshot(self):
        with self.assertRaises(ValueError):
            verify_ignore(b"# No protection\n", ["README.md"], ["local/example.json"])
        with self.assertRaises(ValueError):
            verify_ignore(b"*\n", ["README.md"], ["local/example.json"])

    def test_index_and_head_are_not_worktree(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            def git(*args):
                return subprocess.check_output(["git", *args], cwd=d).strip()
            git("init", "-q", "--template=")
            deny = ["local/example.json"]
            names = {".gitignore", "README.md"}
            (d / ".gitignore").write_bytes(b"/*\n!/.gitignore\n!/README.md\n")
            target = d / "README.md"
            target.write_bytes(b"public\n")
            git("add", ".gitignore", "README.md")
            git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid",
                "-c","commit.gpgsign=false","-c","core.hooksPath=.git/no-hooks","commit","-qm","test")
            target.write_bytes(b"token=" + b"x"*27 + b"\n")
            git("add","README.md")
            target.write_bytes(b"clean working copy\n")
            with self.assertRaises(ValueError):
                verify_tree(d, "index", names, deny)
            self.assertEqual(verify_tree(d, "HEAD", names, deny), git("rev-parse","HEAD^{tree}").decode())
            git("add","README.md")
            (d / "extra").write_bytes(b"test")
            git("add","-f","extra")
            with self.assertRaises(ValueError):
                verify_tree(d, "index", names, deny)


if __name__ == "__main__":
    unittest.main()
