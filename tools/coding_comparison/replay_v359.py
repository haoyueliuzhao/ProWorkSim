"""Read old event prefixes, never send a scored trajectory into the experiment."""

import json
from check_v358 import task
from native_v358r2 import runner as r
from proworksim_coding import structured as s, team_review
from proworksim_coding.temporal import Timeline
from proworksim_coding.reliability import final_state


def before(name, phase="b"):
    return r.read(r.DATA / "runs/local-v358r2fix" / phase / "generation/D" / name / "timeline.json")


def inspect():
    ev = before("sympy__sympy-20590")
    base = ev[0]["project_version"]
    ended = next(
        e["event_id"] for e in ev if e["event_type"] == "session_end" and e["actor"] == "B"
    )
    opportunities = []
    level = 0
    for x in ev:
        if x["event_type"] == "action" and x["actor"] == "A":
            n = x["event_id"]
            p = team_review.progress(ev[:n], base, x["project_version"])
            if p["level"] > level:
                level = p["level"]
                if n > ended:
                    opportunities.append(n)
    assert opportunities
    t = Timeline(
        dict(
            task("sympy__sympy-19495", "D"),
            structured=True,
            team_review=True,
            four_views=True,
            flow=True,
        )
    )
    s.base.opening(t)
    menu = s.contracts(t, s.base.materials(t), 2504800)
    assert "max_tokens" not in menu["REVISE"][1].model_fields
    rejected = []
    for iid in ("matplotlib__matplotlib-25479", "sympy__sympy-19495"):
        for x in before(iid, "a"):
            if x["event_type"] == "partner_decision" and (
                x.get("arguments", {}).get("max_tokens")
                or x.get("error") == "assignment cap exceeds remaining budget"
            ):
                rejected.append(dict(task=iid, event=x["event_id"]))
    assert len(rejected) == 2
    bound = []
    ev = before("sympy__sympy-21612")
    msg = next(e for e in ev if e["event_type"] == "send" and e["actor"] == "A" and e["has_patch"])
    t.current["A"] = msg["project_version"]
    t.send(
        dict(
            author="A",
            recipient="B",
            id=msg["finding"],
            tree=t.current["A"],
            digest="fixture",
            sent_at=0,
            message="published",
        )
    )
    t.emit("independent_inspection", "B")
    _, _, pre = s.state_for(t, {}, 3000000)
    t.emit("decision_window", "controller", "B", keys=[])
    for x in ev[msg["event_id"] :]:
        if (
            x["event_type"] == "partner_decision"
            and x["operation"] == "REVISE"
            and x["status"] == "accepted"
        ):
            args = dict(x["arguments"], assignment_id="AS:" + t.package["B"])
            spec = s.revision(t, "REVISE", args, pre, 2000000)
            assert spec["candidate"] == msg["finding"] and spec["tree"] == t.current["A"]
            bound.append(
                dict(event=x["event_id"], original=args["input_refs"], corrected=spec["inputs"])
            )
    assert len(bound) == 2
    assert (
        final_state(
            dict(termination="finished", finished=True, explicit_finish=True, empty_candidate=True)
        )
        == "EMPTY_SUBMISSION"
    )
    return dict(
        model_calls=0,
        scope="Historical progress stream and isolated field controls, no new outcomes",
        after_exit_progress_events=opportunities,
        issue_only_binding=bound,
        old_cap_incidents=rejected,
        assignment_cap_offered=False,
        empty_submission_is_delivery=False,
    )


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2))
