"""Trace a scripted coding pair in a temporary SDK fixture. No inference, network or scoring."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_coding_surface as fixture

team = fixture.team
ROOT = fixture.local.ROOT


def location(cls):
    return cls.__module__.split(".")[-1] + "." + cls.__name__


class Pair(fixture.Pair):
    def control(self, w, rt, result):
        chains = {}
        stack = []
        live = {}
        mro = type(w).mro()
        levels = {
            name: [location(c) for c in mro if name in vars(c)]
            for name in (
                "_tool_project_action",
                "_action_submit_integration",
                "_action_integrate_patch",
                "test_receipt",
                "_editable_packages",
            )
        }

        def trace(frame, event, arg):
            name = frame.f_code.co_name
            if name not in levels or event not in ("call", "return"):
                return
            fields = frame.f_locals
            if fields.get("self") is not w:
                return
            module = frame.f_globals.get("__name__", "").split(".")[-1]
            if name == "_tool_project_action":
                if event == "call":
                    tool = fields.get("tool", fields.get("action", "unknown"))
                    if not stack:
                        live.clear()
                        live.update(tool=tool, functions=[], submit_methods=0)
                    stack.append(module)
                    live["functions"].append(module + "." + frame.f_code.co_qualname)
                elif stack:
                    stack.pop()
                    if not stack:
                        chains.setdefault(live["tool"], []).append(dict(live))
            if event == "call" and name == "_action_submit_integration" and stack:
                live["submit_methods"] += 1

        old = sys.getprofile()
        sys.setprofile(trace)
        try:
            super().control(w, rt, result)
        finally:
            sys.setprofile(old)
        self.report = dict(
            scenario="scripted pair, no model, no cost or timing inference",
            mro=[location(c) for c in mro if c is not object],
            implementing_classes=levels,
            chains=chains,
        )
        assert chains.get("submit_integration")


if __name__ == "__main__":
    local = fixture.local
    fixture.tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v331"
    local.configure("Q")
    pair = Pair()
    with (
        TemporaryDirectory() as tmp,
        patch.object(fixture, "DEST", Path(tmp)),
        patch.object(local, "dump", lambda *args: None),
    ):
        fixture.sdk.test("Q", submit=True, scenario=pair)
    dest = ROOT / "artifacts/local-v331/dispatch-trace.json"
    dest.write_text(json.dumps(pair.report, indent=2) + "\n")
    print({k: [len(x["functions"]) for x in v] for k, v in pair.report["chains"].items()})
