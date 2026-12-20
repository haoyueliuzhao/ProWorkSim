# ruff: noqa: E402
"""Real SDK and worker isolation with scripted model output, no inference or grade."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from collections import Counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tools")]
from check_v339 import answer, DEFAULT_MODEL
from proworksim_coding.flow_runtime import opening, execute
from proworksim_coding.actor import public_task


class Script:
    model = DEFAULT_MODEL

    def __init__(self, used=0):
        self.used = used
        self.calls = Counter()
        self.first = {}
        self.received = False
        self.seen = False

    @property
    def remaining(self):
        return 5000000 - self.used

    def __call__(self, m, wire):
        self.used += 100
        self.calls[m] += 1
        n = self.calls[m]
        assert n < 12, (m, n)
        if m == "OSA":
            state = json.loads(wire["messages"][1]["content"])
            if not state["organization"]:
                return answer(
                    "BUILD",
                    dict(
                        team=[
                            dict(member="A", role="implement", angle="behavior", contacts=["B"]),
                            dict(member="B", role="analyst", angle="alternative"),
                        ],
                        integrator="A",
                    ),
                )
            assert "mismatch" in state
            if not self.seen and any("unique_peer_marker" in x["claim"] for x in state["evidence"]):
                self.seen = True
                return answer("CHANGE", dict(team=[dict(member="B", check="entry")], next="A"))
            return answer("KEEP", {})
        wire_text = json.dumps(wire)
        state = json.loads(wire["messages"][-1]["content"].split("\n")[2])
        if n == 1 and m != "OSA":
            assert state["coordination"]["phase"] == "independent"
            self.first[m] = state
        if m == "B" and n == 1:
            return answer(
                "share",
                dict(recipient="A", message="unique_peer_marker: an alternate interpretation"),
            )
        if m == "A":
            if state["coordination"]["phase"] == "independent":
                assert "unique_peer_marker" not in wire_text
            elif "unique_peer_marker" in wire_text:
                self.received = True
        if n <= 4:
            return answer("terminal", dict(command="pwd"))
        return answer("finish", dict(message="End of SDK control."))


def run():
    task = public_task(ROOT / "artifacts/local-v344/panel.json", "sphinx-doc__sphinx-8548")
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        build = Script()
        point = opening(task, build, path / "open")
        assert build.calls == {"OSA": 1}
        records = {}
        for arm in ("I", "D"):
            s = Script(build.used)
            term, t = execute(task, arm, s, path / arm, boundary=point)
            assert term["finished"] and s.received and (arm == "D") == s.seen
            if arm == "I":
                assert not s.calls["OSA"]
                first = s.first
            else:
                assert first == s.first
                assert any(
                    e["event_type"] == "transition"
                    and e["status"] == "ACTIVE"
                    and "D5" in t.events[e["source_event"] - 1]["structural"]
                    for e in t.events
                )
            records[arm] = dict(
                calls=s.calls,
                heard_after_private_phase=s.received,
                osa_received=s.seen,
                finished=term["finished"],
            )
        boundary = json.loads((path / "D/boundary.json").read_bytes())
        for arm in ("D7", "FULL"):
            s = Script(5000000 - boundary["remaining"])
            # A restored worker is past its initial SDK turn.
            s.calls.update({"A": 1, "B": 1})
            term, t = execute(task, arm, s, path / arm, boundary=boundary)
            assert term["finished"] and not s.calls["OSA"]
            assert any(
                e["event_type"] == "proposal" and ("D5" in e["structural"]) == (arm == "FULL")
                for e in t.events[boundary["timeline"]["events"][-1]["event_id"] :]
            )
            records[arm] = dict(finished=term["finished"], osa_calls=s.calls["OSA"])
        return dict(
            scripted=True,
            same_initial_context=True,
            opening_tokens=build.used,
            remaining=point["remaining"],
            arms=records,
        )


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
