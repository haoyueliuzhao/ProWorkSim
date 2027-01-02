"""OpenHands callback-side receipts. This module is also sent into the actor."""

import os
import json
import time
import uuid
import tempfile
from pathlib import Path


class CommandCapture:
    def __init__(self, plugin):
        self.root = Path(tempfile.mkdtemp(prefix="pws-pytest-"))
        (self.root / "pws_capture386.py").write_text(plugin)
        self.pending = {}
        self.done = []
        for key, value, sep in (
            ("PYTHONPATH", str(self.root), os.pathsep),
            ("PYTEST_PLUGINS", "pws_capture386", ","),
        ):
            os.environ[key] = sep.join(filter(None, [os.getenv(key), value]))

    def record(self, event):
        if getattr(event, "tool_name", None) != "terminal":
            return
        act = getattr(event, "action", None)
        obs = getattr(event, "observation", None)
        if act is not None and obs is None:
            cid = uuid.uuid4().hex
            self.pending = dict(
                command_id=cid,
                command=str(getattr(act, "command", "")),
                is_input=bool(getattr(act, "is_input", False)),
                started=time.time(),
            )
            try:
                (self.root / "active").write_text(cid)
            except OSError:
                pass
        if obs is None:
            return
        row = self.pending or dict(command_id=uuid.uuid4().hex, command="", started=None)
        self.pending = {}
        metadata = getattr(obs, "metadata", None)
        body = str(getattr(obs, "text", "") or getattr(obs, "output", ""))
        row.update(
            ended=time.time(),
            exit_code=getattr(obs, "exit_code", None),
            cwd=str(
                getattr(obs, "current_working_directory", None)
                or getattr(metadata, "working_dir", None)
                or ""
            ),
            suffix=str(getattr(metadata, "suffix", ""))[-1200:],
            pty=body[:131072]
            if len(body) <= 131072
            else body[:65536] + "\n[omitted]\n" + body[-65536:],
            truncated=len(body) > 131072,
            reports=[],
        )
        for path in self.root.glob("*.json"):
            try:
                if path.is_symlink() or path.stat().st_size > 4194304:
                    continue
                data = json.loads(path.read_bytes())
                if isinstance(data, dict) and data.get("command_id") == row["command_id"]:
                    row["reports"].append(data)
                path.unlink()
            except (ValueError, OSError):
                pass
        self.done.append(row)
