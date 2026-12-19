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
        self.root_offset = 0
        self.report_id = None
        self.progress_id = None
        self.report_size = 0
        self.root_stamp = None

    def scan_command(self, report, token, process):
        # The runner appends one complete JSON line per event. Never rescan a
        # large suite on each poll. Keep incomplete lines for the next read.
        fd = os.open(report, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            ident = (info.st_dev, info.st_ino)
            stamp = (info.st_mtime_ns, info.st_ctime_ns)
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_nlink != 1
                or self.report_id not in (None, ident)
                or info.st_size < self.report_size
                or info.st_size > 128 * 1024**2
                or (
                    self.root_stamp
                    and self.report_size == info.st_size
                    and self.root_stamp != stamp
                )
            ):
                raise ValueError("invalid command journal")
            self.report_id, self.report_size, self.root_stamp = ident, info.st_size, stamp
            stream.seek(self.root_offset)
            while self.root_offset < info.st_size:
                line = stream.readline(min(32 * 1024**2, info.st_size - self.root_offset))
                if not line.endswith(b"\n"):
                    if len(line) >= 32 * 1024**2:
                        raise ValueError("command record over limit")
                    break
                row = json.loads(line)
                self.root_offset += len(line)
                if row.get("event") == "start" and row.get("parent_run_id") is None:
                    if self.root is not None:
                        raise ValueError("ambiguous command root")
                    self.root = row
        if self.root is not None and (
            self.root["token"] != token
            or self.root["pgid"] != process.pid
            or self.root["version"] != "v141-session-bound-framework-observer-r1"
            or self.root["framework"] not in {"pytest", "sympy", "django"}
        ):
            raise ValueError("invalid command binding")

    def poll(self, report, token, process, force=False):
        if self.problem or not force and time.monotonic() - self.last < 0.20:
            return
        self.last = time.monotonic()
        path = Path(str(report) + ".progress")
        try:
            if not path.exists():
                return
            self.scan_command(report, token, process)
            if self.root is None:
                if force:
                    raise ValueError("no completed command root")
                return
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_nlink != 1
                    or self.progress_id not in (None, (info.st_dev, info.st_ino))
                    or info.st_size < self.offset
                    or info.st_size > 16 * 1024 * 1024
                ):
                    raise ValueError("invalid progress journal")
                self.progress_id = (info.st_dev, info.st_ino)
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
