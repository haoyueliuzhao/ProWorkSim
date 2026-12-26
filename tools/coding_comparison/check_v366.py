"""Actual SDK transport, scripted actions, no inference or official feedback."""

from pathlib import Path
from collections import Counter
import sys
import json
from check_v364 import Demo, r, run
from proworksim_coding import pool, stage_prompt


class Probe(Demo):
    def __init__(self, arm):
        super().__init__("D" if arm in ("D0", "D1") else arm)
        self.group = arm
        self.phases = Counter()
        self.routed_to = []

    def __call__(self, m, wire):
        a = wire["_audit"]
        self.phases[a["phase"]] += 1
        if m == "OSA":
            assert "$ref" not in str(wire["tools"])
            assert a["phase"] == "osa"
        else:
            state, guide = wire["messages"][-1]["content"].split("\n", 3)[2:]
            state = json.loads(state)
            assert a["assignment_id"] == state["assignment_id"]
            assert guide.count(pool.INDEPENDENT) == 1
            assert (stage_prompt.STAGES[a["phase"]] in guide) == (self.group == "D1")
            if not self.calls[m] and m != "A":
                assert not a["candidate_snapshot"] and not stage_prompt.visible(wire)
            if state.get("candidate_review"):
                assert a["candidate_snapshot"] == state["candidate_review"]["tree"]
                self.routed_to.append(m)
        return super().__call__(m, wire)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    p = r.read(r.CODE / "artifacts/local-v362/protocol.json")
    public = r.base.public_task(r.CODE / p["panel"], "sympy__sympy-20590")
    out = {}
    for arm in ("D1", "D0", "S", "F3"):
        folder = root / arm
        model = Probe(arm)
        term = run(public, arm, model, folder)
        assert term["finished"]
        events = r.read(folder / "timeline.json")
        if arm in ("D0", "D1"):
            assert model.osa_saw_feedback and set(model.routed_to) == set("BCD")
            assert any(
                e["event_type"] == "artifact_review" and e["status"] == "invalid_target"
                for e in events
            )
            assert not any(e.get("reason") == "input_rebound" for e in events)
        out[arm] = dict(
            delivered=True,
            phases=model.phases,
            private=sorted(model.seen),
            review=sorted(set(model.routed_to)),
            scripted=True,
            model_calls=0,
        )
        print(arm, out[arm], flush=True)
    r.write(r.CODE / "artifacts/local-v366/sdk.json", out)
