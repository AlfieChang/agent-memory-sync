"""Verify a fixed Git tree. Reads file contents from Git, never from a mixed checkout."""
import argparse
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = frozenset("""
.gitattributes
.github/ISSUE_TEMPLATE/bug_report.md
.github/ISSUE_TEMPLATE/feature_request.md
.github/pull_request_template.md
.gitignore
AGENTS.md
CHANGELOG.md
CONTRIBUTING.md
README.md
SECURITY.md
agent-instructions.md
docs/agent-workflow.md
memory.py
schedule.ps1
test_memory.py
tools/check_repo.py
tools/test_check_repo.py
""".split())
IGNORED = [
    "CURRENT.md",
    "status.txt",
    "records.json",
    "pending/item.json",
    "queue/tmp.json",
    "backup.tar",
    "session.md",
    "state/status.txt",
    "sync.local.json",
    "device.json",
    "personal.md",
    "store.git/config",
    "private/key",
    "user.py",
    ".env",
    "scratch.py",
    "data/dump.json"
]
RULES = {
    "local user path": r'(?i)(?:[a-z]:[\\/]+(?:users|documents and settings|workbuddy|codex)[\\/]|/(?:users|home)/[\w.-]+/)',
    "key material": r'-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----|(?:github_pat_|gh[pousr]_|sk-)[a-zA-Z0-9_-]{16,}',
    "credential URL": r'(?i)https?://[^/\s:@]+:[^/\s@]+@',
    "literal secret": r'(?i)["\x27]?(?:token|api[_-]?key|secret|password|access_token|refresh_token|client_secret)["\x27]?\s*[:=]\s*["\x27]?[a-z0-9_\-]{20,}',
    "private network": r'(?<!\d)(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.\d{1,3}\.\d{1,3}(?!\d)',
}


def git(root, *args, payload=None):
    return subprocess.check_output(["git", *args], cwd=root, input=payload, stderr=subprocess.DEVNULL)


def check_file(name, mode, data):
    if name not in ALLOWED or mode != "100644":
        return ["unexpected path or file mode"]
    if len(data) > 650_000:
        return ["too large"]

    try:
        text = data.decode("utf-8-sig")
        if name.endswith(".json"):
            json.loads(text)
        if name.endswith(".py"):
            compile(text, name, "exec")
    except (ValueError, SyntaxError, UnicodeError):
        return ["invalid source"]
    found = [k for k, v in RULES.items() if re.search(v, text)]
    if "\0" in text:
        found.append("binary")
    return found


def verify_ignore(content, names, denied):
    # A working-copy edit or a global ignore rule must not mask a staged mistake.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        git(root, "init", "-q", "--template=")
        (root / ".gitignore").write_bytes(content)
        exclude = root / ".git" / "empty"
        exclude.touch()
        paths = sorted(set(names) | set(denied))
        res = subprocess.run(
            ["git", "-c", "core.excludesFile="+exclude.as_posix(), "check-ignore",
             "--no-index", "-z", "--stdin"], cwd=root, capture_output=True,
            input=("\0".join(paths)+"\0").encode(),
        )
        if res.returncode not in (0, 1):
            raise ValueError("Cannot evaluate ignore rules")
        actual = set(res.stdout.decode().split("\0")) - {""}
        if actual != set(denied):
            raise ValueError("Incorrect public/private boundary: " + ", ".join(sorted(set(denied) ^ actual)))


def verify_tree(root, ref, names=ALLOWED, denied=IGNORED):
    if ref not in ("index", "HEAD"):
        raise ValueError("Expected index or HEAD")
    tree = git(root, "write-tree") if ref == "index" else git(root, "rev-parse", "HEAD^{tree}")
    tree = tree.decode().strip()
    objects = []
    for entry in git(root, "ls-tree", "-rz", "-l", tree).split(b"\0"):
        if not entry:
            continue
        meta, raw = entry.split(b"\t", 1)
        name = raw.decode()
        mode, kind, oid, size = meta.decode().split()
        if kind != "blob" or name not in names or mode != "100644" or int(size) > 650_000:
            raise ValueError("Unexpected file, link, executable, size or submodule")
        objects.append((name, mode, oid))
    seen = {n for n, _, _ in objects}
    if seen != set(names):
        raise ValueError("Missing paths: " + ", ".join(sorted(set(names) - seen)))
    request = "".join(oid+"\n" for _, _, oid in objects).encode()
    stream = io.BytesIO(git(root, "cat-file", "--batch", payload=request))
    errors = []
    for name, mode, oid in objects:
        key, kind, length = stream.readline().decode().split()
        data = stream.read(int(length))
        if key != oid or kind != "blob" or len(data) != int(length) or stream.read(1) != b"\n":
            raise ValueError("Object read failed")
        errors.extend(name + " / " + item for item in check_file(name, mode, data))
        if name == ".gitignore":
            verify_ignore(data, names, denied)
    if errors:
        raise ValueError("\n".join(errors))
    return tree


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--head", action="store_true", help="check HEAD instead of the staging area")
    args = parser.parse_args()
    try:
        print("PASS", len(ALLOWED), "files", verify_tree(ROOT, "HEAD" if args.head else "index"))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        raise SystemExit("Release check failed: " + str(exc))
