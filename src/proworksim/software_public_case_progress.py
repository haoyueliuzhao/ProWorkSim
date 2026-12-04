"""Read completed SymPy calls from the command that actually executed them, including on timeout."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat


def completed_cases(report, *, token, pgid):
    """Independent feedback only. No suite endpoint or incomplete invocation is inferred."""
    journal_path = Path(report)
    progress_path = journal_path.with_name(journal_path.name + ".named")
    if not progress_path.is_file():
        return {"status": "no_completed_calls", "nodes": {}}
    size_limit = 2 * 1024 * 1024
    try:
        with journal_path.open("rb") as stream:
            journal = stream.read(size_limit + 1)
        fd = os.open(progress_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("not a regular private observation file")
            progress = stream.read(size_limit + 1)
        if max(len(progress), len(journal)) > size_limit:
            raise ValueError("over the observation byte limit")
        records = [json.loads(s) for s in journal.splitlines()]
        roots = [r for r in records if r.get("event") == "start" and r.get("parent_run_id") is None]
        if len(roots) != 1:
            raise ValueError("ambiguous root")
        root = roots[0]
        if (
            root.get("version") != "v141-session-bound-framework-observer-r1"
            or root["token"] != token
            or root["pgid"] != pgid
            or root["framework"] != "sympy"
            or type(root["pid"]) is not int
            or root["pid"] <= 0
            or not root["run_id"]
        ):
            raise ValueError("unbound root")
        rows = progress.splitlines(keepends=True)
        if rows and not rows[-1].endswith(b"\n"):
            rows.pop()  # Interrupted final write can only lose the last observation.
        nodes = {}
        for seq, line in enumerate(rows, 1):
            r = json.loads(line)
            if (
                any(r[k] != root[k] for k in ("token", "run_id", "framework", "pid", "pgid"))
                or r["seq"] != seq
            ):
                raise ValueError("case does not belong to this root")
            node, state = r["nodeid"], r["outcome"]
            path, sep, name = node.partition("::")
            relative = PurePosixPath(path)
            if (
                not sep
                or relative.is_absolute()
                or ".." in relative.parts
                or relative.suffix != ".py"
                or not name.isidentifier()
                or node in nodes
                or state not in ("passed", "failed", "error")
            ):
                raise ValueError("ambiguous named call")
            nodes[node] = state
        return {
            "status": "observed" if nodes else "no_completed_calls",
            "nodes": nodes,
            "run_id": root["run_id"],
            "progress_sha256": hashlib.sha256(progress).hexdigest(),
            "session_journal_sha256": hashlib.sha256(journal).hexdigest(),
        }
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        return {"status": "unverifiable", "reason": str(exc)[:150], "nodes": {}}
