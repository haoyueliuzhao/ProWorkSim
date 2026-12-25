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
        self.osa_saw_feedback = False

    def __call__(self, m, wire):
        self.calls[m] += 1
        self.used += 100
        n = self.calls[m]
        assert n < 26, (m, n)
        if m == "OSA":
            assert self.arm == "D"
            s = json.loads(wire["messages"][1]["content"])
            menu = [x["function"]["name"] for x in wire["tools"]]
            if any(
                "sympy/core/tests/test_arit.py" in row["available"]
                for row in s["verification"]["blocked_attempts"]
            ):
                self.osa_saw_feedback = True

            def spec(i):
                return dict(
                    product="diagnosis",
                    question=[
                        "regression",
                        "compatibility",
                        "entrypoint",
                        "boundary",
                        "verification",
                    ][i],
                    input_case="issue",
                    reason="private_decision_canary",
                )

            if n == 1:
                return answer("ADD_MEMBER", dict(assignments=[spec(i) for i in range(3)]))
            if "PAUSE" in menu and not self.paused:
                self.paused = True
                return answer("PAUSE", dict(member="C", until="candidate"))
            if (
                not self.routed
                and "ROUTE" in menu
                and "D:" + str(s["candidate_id"]) in s["routable"]
                and self.paused
            ):
                self.routed = True
                return answer("ROUTE", dict(delivery="D:" + s["candidate_id"]))
            if self.requested and "END" in menu and n == 5:
                return answer("END", dict(member="B"))
            if self.routed and not self.requested:
                self.requested = True
                return answer("REVISE_ASSIGNMENT", dict(member="B", **spec(4)))
            return answer("KEEP", {})
        state = check_surface(wire)
        assert "private_decision_canary" not in str(wire)
        assert "team_work" not in state
        if m == "A":
            if n == 1:
                return answer(
                    "terminal", dict(command="echo '# earlier marker' >> sympy/core/symbol.py")
                )
            if n == 3:
                return answer(
                    "terminal", dict(command="echo '# pool marker' >> sympy/core/symbol.py")
                )
            if n == 5:
                earlier = next(
                    v["tree"]
                    for v in state["verification_feedback"]["candidates"]
                    if not v["current"]
                )
                return answer(
                    "terminal",
                    dict(
                        command=f"git show {earlier}:sympy/core/symbol.py | grep -F 'earlier marker'"
                    ),
                )
            if n == 6:
                return answer(
                    "public_test",
                    dict(mode="compare", target="sympy/core/tests/test_arit.py::invalid_selector"),
                )
            if n == 7:
                assert any(
                    "sympy/core/tests/test_arit.py" in row["available"]
                    for row in state["verification_feedback"]["blocked_attempts"]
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
        if m == "B" and n == 3 and self.arm == "D":
            fid = state["candidate_review"]["finding"]
            local = json.loads(wire["messages"][-2]["content"].split("\n", 1)[1])
            assert local["review_targets"][fid]["tree"] == state["candidate_review"]["tree"]
            return answer(
                "public_test",
                dict(
                    mode="compare",
                    target="sympy/core/tests/test_arit.py::invalid_selector",
                    finding=fid,
                ),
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
        model.pause_after = 4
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
        restarted.osa_saw_feedback = model.osa_saw_feedback
        restarted.routed = model.routed
        restarted.requested = model.requested
        model = restarted
        folder = folder.with_name(folder.name + "-continued")
        term = run(public, arm, model, folder, boundary=boundary)
    else:
        term = run(public, arm, model, folder)
    events = r.read(folder / "timeline.json")
    if arm == "D":
        assert term["finished"] and model.osa_saw_feedback
        reviews = [e for e in events if e["event_type"] == "artifact_review" and e["actor"] == "B"]
        assert (
            reviews
            and reviews[0]["status"] == "invalid_target"
            and reviews[0]["result"]["available"]
        )
        assert [e for e in events if e["actor"] == "A" and e["event_type"] == "action"][4][
            "exit_codes"
        ] == [0]
        assert any(
            e["event_type"] == "review_import"
            and e["status"] == "verified_tree"
            and e["actor"] == "B"
            for e in events
        )
        assert not any(e.get("reason") == "input_rebound" for e in events)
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
