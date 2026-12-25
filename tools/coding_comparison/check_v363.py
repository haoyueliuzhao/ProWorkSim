"""No inference. Exercise the actual SDK, candidate routing and the roster."""

from pathlib import Path
from collections import Counter
import sys
import json
import time
from check_v354_sdk import Script, answer, check_surface
from native_v362 import r
from proworksim_coding.pool import run, Paused, take_boundary


class Demo(Script):
    budget = 5000000
    delivery_guard = True

    def __init__(self, arm):
        super().__init__()
        self.arm = arm
        self.seen = set()
        self.routed = False
        self.paused = False
        self.requested = False

    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        n = self.calls[m]
        assert n < 26, (m, n)
        if m == "OSA":
            assert self.arm == "D"
            s = json.loads(wire["messages"][1]["content"])
            menu = [x["function"]["name"] for x in wire["tools"]]

            def spec(i):
                return dict(
                    product="diagnosis",
                    question=f"Check behavior {i}",
                    input_case=f"Case {i}",
                    expected_observation=f"Observation {i}",
                )

            if n == 1:
                return answer("ADD_MEMBER", dict(assignments=[spec(i) for i in range(3)]))
            if "PAUSE" in menu and not self.paused:
                self.paused = True
                return answer("PAUSE", dict(member="C", until="candidate"))
            if not self.routed and "ROUTE" in menu and s["candidate_id"]:
                self.routed = True
                return answer("ROUTE", dict(delivery="D:" + s["candidate_id"]))
            if self.requested and "END" in menu and n == 5:
                return answer("END", dict(member="B"))
            if self.routed and not self.requested:
                self.requested = True
                return answer("REVISE_ASSIGNMENT", dict(member="B", **spec(4)))
            return answer("KEEP", {})
        state = check_surface(wire)
        if m == "A":
            if n == 3:
                return answer(
                    "terminal", dict(command="echo '# pool marker' >> sympy/core/symbol.py")
                )
            if n >= 9:
                return answer("finish", dict(message="Scripted only"))
            time.sleep(0.2)
            return answer("terminal", dict(command=f"echo owner-{n}"))
        if n == 1:
            assert not state["capabilities"]["share"] and not state.get("team_work")
            self.seen.add(m)
            return answer(
                "file_editor",
                dict(command="view", path="/testbed/sympy/core/symbol.py", view_range=[1, 5]),
            )
        if n in (2, 5):
            return answer("share", dict(message=f"Worker {m} no_new_evidence {n}"))
        if n >= 7:
            return answer("finish", dict(message="no_new_evidence; checked public file."))
        return answer("terminal", dict(command=f"echo {m}-{n}"))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    arm = sys.argv[2]
    model = Demo(arm)
    p = r.read(r.CODE / "artifacts/local-v362/protocol.json")
    public = r.base.public_task(r.CODE / p["panel"], "sympy__sympy-20590")
    if arm == "D":
        model.pause_after = 2
        try:
            run(public, arm, model, folder)
        except Paused:
            pass
        else:
            raise AssertionError("handoff not reached")
        restarted = Demo(arm)
        boundary = take_boundary(folder, public, arm, restarted)
        assert restarted.used == model.used and len(boundary["states"]) == 4
        restarted.calls = model.calls
        restarted.seen = model.seen
        restarted.paused = model.paused
        model = restarted
        folder = folder.with_name(folder.name + "-continued")
        term = run(public, arm, model, folder, boundary=boundary)
    else:
        term = run(public, arm, model, folder)
    events = r.read(folder / "timeline.json")
    print(
        json.dumps(
            dict(
                term=term,
                actions=Counter(
                    e.get("operation") for e in events if e["event_type"] == "partner_decision"
                ),
                calls=dict(model.calls),
                independent=sorted(model.seen),
            )
        )
    )
