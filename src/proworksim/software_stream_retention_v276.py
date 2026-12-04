"""Command-bound incremental case observations inside a private actor; the native suite verdict remains authoritative."""

from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import time
from types import FunctionType, SimpleNamespace

PREFIX = b"PWS_CASE_V276 "


class Reader:
    def __init__(self, binding):
        self.binding = binding
        self.offset = 0
        self.sequence = 0
        self.root = None
        self.head = None
        self.last = 0
        self.problem = None
        self.count = 0
        self.rootsize = -1

    def poll(self, report, token, process, force=False):
        if self.problem or not force and time.monotonic() - self.last < 0.20:
            return
        self.last = time.monotonic()
        path = Path(str(report) + ".progress")
        try:
            if not path.exists():
                return
            size = os.stat(report).st_size
            if size != self.rootsize:
                if size > 2 * 1024 * 1024:
                    raise ValueError("root journal over limit")
                root_rows = [
                    json.loads(line)
                    for line in Path(report).read_bytes().splitlines(keepends=True)
                    if line.endswith(b"\n")
                ]
                roots = [
                    v
                    for v in root_rows
                    if v.get("event") == "start" and v.get("parent_run_id") is None
                ]
                if len(roots) != 1:
                    raise ValueError("ambiguous command root")
                root = roots[0]
                if (
                    root["token"] != token
                    or root["pgid"] != process.pid
                    or root["version"] != "v141-session-bound-framework-observer-r1"
                    or root["framework"] not in {"pytest", "sympy", "django"}
                ):
                    raise ValueError("invalid command binding")
                if self.root and self.root["run_id"] != root["run_id"]:
                    raise ValueError("root changed")
                self.root = root
                self.rootsize = size
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_nlink != 1
                    or info.st_size < self.offset
                    or info.st_size > 16 * 1024 * 1024
                ):
                    raise ValueError("invalid progress journal")
                stream.seek(self.offset)
                while line := stream.readline(8192):
                    if not line.endswith(b"\n"):
                        if len(line) >= 8192:
                            raise ValueError("invalid record")
                        break
                    r = json.loads(line)
                    root = self.root
                    if (
                        not root
                        or any(
                            r[k] != root[k] for k in ("run_id", "framework", "pid", "pgid", "token")
                        )
                        or r["seq"] != self.sequence + 1
                        or not isinstance(r["node"], str)
                        or not 0 < len(r["node"]) <= 512
                        or r["status"]
                        not in {"passed", "failed", "error", "skipped", "xfailed", "xpassed"}
                    ):
                        raise ValueError("unbound case observation")
                    self.offset += len(line)
                    self.sequence += 1
                    fact = dict(
                        binding=self.binding,
                        run_id=root["run_id"],
                        framework=root["framework"],
                        seq=self.sequence,
                        node=r["node"],
                        status=r["status"],
                    )
                    head = sha256(
                        json.dumps(
                            [self.head, fact],
                            sort_keys=True,
                            separators=(",", ":"),
                            ensure_ascii=False,
                        ).encode()
                    ).hexdigest()
                    os.write(
                        2,
                        PREFIX
                        + json.dumps(
                            dict(fact=fact, previous=self.head, head=head), separators=(",", ":")
                        ).encode()
                        + b"\n",
                    )
                    self.head = head
                    self.count += 1
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            self.problem = type(e).__name__ + ": " + str(e)[:140]


def instrument(factory, loader, retention_root, *, binding, root=None):
    base = loader(root)
    seam = "                observed = os.waitid("
    if base._retention_source.count(seam) != 1:
        raise ValueError("unexpected public command implementation")
    reader = Reader(binding)
    replacement = base._retention_source.replace(
        seam, "                _live_reader.poll(report, token, process)\n" + seam
    )
    local = SimpleNamespace(
        **{**vars(base), "_live_reader": reader, "_retention_source": replacement}
    )
    fn = FunctionType(
        factory.__code__,
        {**factory.__globals__, "load_base": lambda root=None: local},
        factory.__name__,
        factory.__defaults__,
        factory.__closure__,
    )
    execute = fn(retention_root, binding=binding, root=root)
    retain = execute.__globals__["_retain"]

    def completed(report, log, **kw):
        reader.poll(report, kw["token"], kw["process"], force=True)
        receipt = retain(report, log, **kw)
        receipt["live_case_stream"] = {
            "records": reader.count,
            "head": reader.head,
            "error": reader.problem,
        }
        return receipt

    execute.__globals__["_retain"] = completed
    return execute
