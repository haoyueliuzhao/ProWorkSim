"""Offline dynamic-only SDK test. Count the rendered decision and worker prompts."""

from collections import Counter
from pathlib import Path
import json
import sys

from check_v364 import Demo, r, run
from proworksim_coding import pool


class Probe(Demo):
    def __init__(self):
        super().__init__("D")
        self.base = Counter()
        self.candidate = Counter()
        self.windows = 0

    def __call__(self, m, wire):
        if m == "OSA":
            data = json.loads(wire["messages"][1]["content"])
            assert data["coverage"]["consider_falsification"] == bool(data["candidate_id"])
            assert "expected_observation" not in json.dumps(wire["tools"])
            self.windows += int(bool(data["candidate_id"]))
        else:
            state, guide = wire["messages"][-1]["content"].split("\n", 3)[2:]
            state = json.loads(state)
            assert guide.count(pool.INDEPENDENT) == 1
            self.base[m] += 1
            if self.base[m] == 1 and m != "A":
                assert "other_active_directions" not in state and pool.FIRST in guide
            if state.get("candidate_review"):
                assert pool.CHALLENGE in guide
                self.candidate[m] += 1
            for k, info in state.get("other_active_directions", {}).items():
                assert k != m and set(info) <= {"product", "focus", "input_case"}
        return super().__call__(m, wire)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    model = Probe()
    plan = r.read(r.CODE / "artifacts/local-v362/protocol.json")
    public = r.base.public_task(r.CODE / plan["panel"], "sympy__sympy-20590")
    term = run(public, "D", model, folder)
    assert term["finished"] and model.windows and model.osa_saw_feedback
    assert set(model.base) == set("ABCD") and model.seen == set("BCD")
    assert set(model.candidate) == set("BCD")
    out = dict(
        scripted=True,
        model_calls=0,
        arm="D",
        delivered=term["finished"],
        first_private=sorted(model.seen),
        worker_prompts=model.base,
        challenge_prompts=model.candidate,
        candidate_decisions=model.windows,
    )
    dest = r.CODE / "artifacts/local-v365"
    dest.mkdir(exist_ok=True, parents=True)
    r.write(dest / "sdk.json", out)
    print(out)
