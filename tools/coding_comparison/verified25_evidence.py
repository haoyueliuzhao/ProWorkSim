"""Capture the actual worktree without modifying the solver's index."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def snapshot(repo):
    def git(*args, env=None):
        return subprocess.check_output(["git", *args], cwd=repo, env=env).decode().strip()

    with tempfile.TemporaryDirectory() as temp:
        index = Path(temp) / "index"
        real = Path(repo) / git("rev-parse", "--git-path", "index")
        if real.exists():
            shutil.copyfile(real, index)
        env = dict(os.environ, GIT_INDEX_FILE=str(index))
        git("add", "-A", "--", ".", env=env)
        return {"tree": git("write-tree", env=env), "head": git("rev-parse", "HEAD")}


def changes(repo, before, after):
    return subprocess.check_output(
        [
            "git",
            "diff",
            "--binary",
            "--full-index",
            "--no-ext-diff",
            "--no-textconv",
            before["tree"],
            after["tree"],
            "--",
        ],
        cwd=repo,
    ).decode("utf-8", "surrogateescape")


def voting_record(folder, selected, iid):
    import json
    from collections import Counter
    from hashlib import sha256

    samples = []
    keys = []
    patches = []
    for i in range(10):
        row = json.loads((folder / f"output_{i}_normalized.jsonl").read_text())
        if row["instance_id"] != iid:
            raise ValueError("Unexpected candidate identity")
        keys.append(row["normalized_patch"].strip())
        patches.append(row["model_patch"])
    counts = Counter(keys)
    eligible = [i for i, key in enumerate(keys) if key]
    winner = max(eligible, key=lambda i: counts[keys[i]], default=None)
    if selected != (patches[winner] if winner is not None else ""):
        raise ValueError("Archived votes disagree with native selection")
    for i, key in enumerate(keys):
        samples.append(
            dict(
                sample=i,
                normalized_sha256=sha256(key.encode()).hexdigest(),
                votes=counts[key] if key else 0,
                eligible=bool(key),
            )
        )
    return dict(samples=samples, selected=winner, tie_break="first eligible sample")


def archive(root, method, output):
    """Stream only regular solver artifacts. No host-side extraction."""
    import tarfile

    patterns = {
        "OpenHands-Single": ["termination.json", "last-worktree.patch"],
        "Agentless": ["repair/output*.jsonl", "selected.jsonl", "votes.json"],
        "MAGIS": ["magis/exp/SWE-bench/*/*/gen*.patch", "result*.json"],
    }
    with tarfile.open(fileobj=output, mode="w|gz") as tar:
        for pattern in patterns[method]:
            for path in sorted(root.glob(pattern)):
                if path.is_file() and path.resolve() == path:
                    tar.add(path, arcname=str(path.relative_to(root)), recursive=False)


if __name__ == "__main__":
    import sys

    archive(Path("/tmp/pws"), sys.argv[1], sys.stdout.buffer)
