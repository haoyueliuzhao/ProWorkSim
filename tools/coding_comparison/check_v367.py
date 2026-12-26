"""Actual SDK transport, scripted actions, no inference or official feedback."""

from pathlib import Path
from collections import Counter
import sys
import json
from check_v364 import Demo, r, run, answer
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
            self.calls[m] += 1
            self.used += 100
            menu = {v["function"]["name"] for v in wire["tools"]}
            data = json.loads(wire["messages"][1]["content"])
            if data["verification"]["blocked_attempts"]:
                self.osa_saw_feedback = True
            n = self.calls[m]
            if n == 1:
                return answer(
                    "ADD_MEMBER",
                    dict(
                        assignments=[
                            dict(job=k, input_case="issue")
                            for k in ["compatibility", "boundary", "cause"]
                        ]
                    ),
                )
            if n == 2:
                return answer("END", dict(member="A"))
            if n == 3:
                assert (
                    "FOCUS_OWNER" in menu and "KEEP" in menu and data["invalid_operation"] == "END"
                )
                return answer("FOCUS_OWNER", dict(focus="verify"))
            if "RESUME" in menu and self.paused and not self.requested:
                self.requested = True
                return answer("RESUME", dict(member="C"))
            if "PAUSE" in menu and not self.paused:
                self.paused = True
                return answer("PAUSE", dict(member="C", until="report"))
            if self.requested and not self.routed and "REVISE_ASSIGNMENT" in menu:
                self.routed = True
                return answer(
                    "REVISE_ASSIGNMENT", dict(job="patch", input_case="issue", member="D")
                )
            return answer("KEEP", {})
        else:
            state, guide = wire["messages"][-1]["content"].split("\n", 3)[2:]
            state = json.loads(state)
            assert a["assignment_id"] == state["assignment_id"]
            assert guide.count(pool.INDEPENDENT) == 1
            assert (stage_prompt.STAGES[a["phase"]] in guide) == (self.group == "D1")
            if m == "A" and self.calls[m] == 6:
                assert state.get("test_recovery")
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
            ops = [
                e["operation"]
                for e in events
                if e["event_type"] == "partner_decision" and e["status"] == "accepted"
            ]
            print(arm, ops, model.routed_to, flush=True)
            assert model.osa_saw_feedback and "B" in model.routed_to
            assert {"FOCUS_OWNER", "RESUME", "REVISE_ASSIGNMENT"} <= set(ops)
            assert not any(
                e["event_type"] == "organization_result" and e["status"] == "rejected"
                for e in events
            )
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

    class Decline(Demo):
        def __call__(self, m, wire):
            self.used += 100
            assert [t["function"]["name"] for t in wire["tools"]] == ["decline"]
            return answer("decline", dict(reason="No candidate"))

    model = Decline("S")
    model.used = 4800000
    term = run(public, "S", model, root / "decline")
    assert term["declined"] and not term["explicit_finish"] and not term["finished"]
    out["decline"] = term["delivery_status"]
    r.write(r.CODE / "artifacts/local-v367/sdk.json", out)
