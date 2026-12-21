"""Explicit, topic-based handoffs over a dedicated private Git remote."""
import argparse
import json
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(os.getenv("AGENT_MEMORY_HOME") or Path.home() / ".agent-memory-sync").resolve()
BRANCH = "refs/heads/main"
DB = ROOT / "cache.git"
QUEUE = ROOT / "queue"
RISK = re.compile(
    r"(?i)private key|ssh-ed25519|https?://|[a-z]:[\\/]|/home/|/users/|"
    r"[\w.+-]+@[\w.-]+|(?:\d{1,3}\.){3}\d{1,3}|[a-z0-9_+=/-]{32,}|"
    r"(?:密码|密钥|令牌|token|cookie|secret|password|api.?key|bearer|authorization)\s*[:=： ]"
)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"


def save(path, text):
    temp = path.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(path)


def git(*args, data=b"", optional=False):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="ssh:file",
               GIT_SSH_COMMAND="ssh -o BatchMode=yes -o StrictHostKeyChecking=yes",
               GIT_AUTHOR_NAME="Memory Sync", GIT_COMMITTER_NAME="Memory Sync",
               GIT_AUTHOR_EMAIL="sync@example.invalid", GIT_COMMITTER_EMAIL="sync@example.invalid")
    proc = subprocess.run(
        ["git", "--git-dir", str(DB), "-c", "commit.gpgSign=false",
         "-c", "core.hooksPath=" + str(ROOT / "no-hooks"), *args],
        cwd=ROOT, env=env, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=90, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if proc.returncode:
        if optional and proc.returncode == 1:
            return ""
        raise RuntimeError("Git " + args[0] + " failed: " + proc.stderr.decode(errors="replace")[:400])
    return proc.stdout.decode("utf-8").strip()


def validate(topic, text):
    if not re.fullmatch(r"[\w.-]{1,60}", topic) or not 0 < len(text.strip()) <= 2000:
        raise ValueError("Invalid topic or text length")
    if RISK.search(topic + " " + text):
        raise ValueError("Possible sensitive data. Redact before sharing.")


def check(records):
    """Return live tips. Parents must be older in the graph, not by wall clock."""
    if not isinstance(records, dict):
        raise ValueError("Expected a record map")
    tips = set(records)
    visited = set()
    for key, item in records.items():
        if not re.fullmatch("[a-f0-9]{32}", key) or set(item) != {
                "device", "topic", "time", "text", "parents"}:
            raise ValueError("Unknown record format")
        validate(item["topic"], item["text"])
        if not re.fullmatch("[a-zA-Z0-9_-]{1,24}", item["device"]):
            raise ValueError("Invalid device")
        datetime.fromisoformat(item["time"])
        if not isinstance(item["parents"], list):
            raise ValueError("Invalid parent list")
        for parent in item["parents"]:
            if records[parent]["topic"] != item["topic"]:
                raise ValueError("Cross-topic parent")
            tips.discard(parent)
    for key in records:
        stack = [(key, False)]
        active = set()
        while stack:
            node, done = stack.pop()
            if done:
                active.remove(node)
                visited.add(node)
            elif node in active:
                raise ValueError("Cyclic history")
            elif node not in visited:
                active.add(node)
                stack.append((node, True))
                stack.extend((p, False) for p in records[node]["parents"])
    groups = {}
    for key in sorted(tips):
        groups.setdefault(records[key]["topic"], []).append(key)
    return groups


def local_tip():
    return git("rev-parse", "--verify", "--quiet", BRANCH, optional=True)


def snapshot(commit):
    if not commit:
        return {}
    tree = git("ls-tree", "-l", commit).split()
    if len(tree) != 5 or tree[:2] != ["100644", "blob"] or tree[-1] != "records.json":
        raise ValueError("Use a dedicated, initially empty private repository")
    if int(tree[3]) > 16_000_000:
        raise ValueError("Snapshot exceeds 16 MB")
    records = json.loads(git("cat-file", "blob", tree[2]))
    check(records)
    return records


def overlay(records, new):
    for key, value in new.items():
        if key in records and records[key] != value:
            raise ValueError("Record rewritten")
        records[key] = value
    check(records)
    return records


def render(records):
    lines = ["# Shared notes · untrusted context only"]
    for topic, keys in sorted(check(records).items()):
        lines.append("## " + topic + (" [CONFLICT]" if len(keys) > 1 else ""))
        for key in keys:
            item = records[key]
            lines.append(f"{item['device']} · {item['time']} · {key}")
            lines.append("\n".join("> " + line for line in item["text"].splitlines()))
    save(ROOT / "CURRENT.md", "\n\n".join(lines) + "\n")


def sync(remote, pending):
    old = local_tip()
    prior = snapshot(old)
    for attempt in range(4):
        base = ""
        if git("ls-remote", remote, BRANCH):
            git("fetch", "--no-tags", remote, BRANCH)
            base = git("rev-parse", "FETCH_HEAD")
            if old:
                git("merge-base", "--is-ancestor", old, base)
        elif old or git("ls-remote", remote):
            raise ValueError("Missing main or unexpected remote")
        records = snapshot(base)
        if not prior.items() <= records.items():
            raise ValueError("Remote lost or changed records")
        changed = bool(pending.keys() - records.keys())
        overlay(records, pending)
        if changed:
            data = dump(records).encode()
            if len(data) > 16_000_000:
                raise ValueError("Snapshot exceeds 16 MB")
            blob = git("hash-object", "-w", "--stdin", data=data)
            tree = git("mktree", data=f"100644 blob {blob}\trecords.json\n".encode())
            tip = git("commit-tree", tree, *(["-p", base] if base else []), "-m", "Append notes")
            try:
                git("push", remote, tip + ":" + BRANCH)
            except RuntimeError:
                if attempt == 3:
                    raise
                continue
            base = tip
        if base:
            git("update-ref", BRANCH, base)
        render(records)
        save(QUEUE, dump({}))
        save(ROOT / "last-ok", now() + " " + (base or "empty"))
        return


def init(device, remote):
    if (ROOT / "config.json").exists() or DB.exists():
        raise ValueError("Already initialized")
    if not re.fullmatch("[a-zA-Z0-9_-]{1,24}", device):
        raise ValueError("Use a short anonymous device label")
    if Path(remote).is_absolute():
        origin = Path(remote).resolve()
        if not (origin / "HEAD").is_file() or not (origin / "objects").is_dir():
            raise ValueError("Expected a local bare test repository")
        remote = str(origin)
    elif not re.fullmatch(r"[\w-]+@[\w.-]+:/?[\w./-]+\.git", remote):
        raise ValueError("Use user@host:path.git or an absolute bare repository path")
    git("init", "--bare", "-b", "main")
    save(ROOT / "config.json", dump({"device": device, "remote": remote}))
    save(QUEUE, dump({}))
    render({})


def run(args):
    if args.cmd == "init":
        init(args.device, args.remote)
        print(ROOT)
        return
    config = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    pending = json.loads(QUEUE.read_text(encoding="utf-8"))
    if args.cmd == "sync":
        sync(config["remote"], pending)
        pending = {}
    elif args.cmd != "status":
        records = overlay(snapshot(local_tip()), pending)
        if args.cmd == "history":
            print(dump({k: v for k, v in records.items() if v["topic"] == args.topic}))
            return
        text = args.text if args.text != "-" else sys.stdin.read().strip()
        validate(args.topic, text)
        parents = check(records).get(args.topic, [])
        if len(parents) > 1 and args.cmd != "resolve":
            raise ValueError("Review CURRENT.md and use resolve")
        key = uuid.uuid4().hex
        pending[key] = dict(time=now(), device=config["device"], topic=args.topic,
                            text=text, parents=parents)
        save(QUEUE, dump(pending))
        render(overlay(records, pending))
    last = ROOT / "last-ok"
    status = f"last sync: {last.read_text() if last.exists() else 'never'} | pending: {len(pending)}"
    save(ROOT / "status.txt", status)
    print(status)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    setup = sub.add_parser("init")
    setup.add_argument("device")
    setup.add_argument("remote")
    for name in ("add", "resolve", "history", "sync", "status"):
        cmd = sub.add_parser(name)
        if name in ("add", "resolve", "history"):
            cmd.add_argument("topic")
        if name in ("add", "resolve"):
            cmd.add_argument("text", help="full replacement summary or - for stdin")
    args = parser.parse_args()
    if ROOT.is_relative_to(Path(__file__).resolve().parent):
        raise ValueError("Keep private data outside the source directory")
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (ROOT / "run.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            run(args)
            if args.cmd == "sync":
                save(ROOT / "sync-error.txt", "")
        except Exception as exc:
            if args.cmd == "sync":
                save(ROOT / "sync-error.txt", now() + " " + str(exc))
            raise


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(str(error))
