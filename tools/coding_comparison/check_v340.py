"""Eight temporal controls. Historical prefixes + named counterfactual probes, no model."""

from pathlib import Path
import json
import sys

sys.path[:0] = [
    str(Path(__file__).resolve().parent),
    str(Path(__file__).resolve().parents[2] / "src"),
]
from checkpoint_v340 import ART, history, project, load_point, POINTS, SAVE
from proworksim_coding.timing_policy import compile_opening, alternatives, apply, decision_wire
from copy import deepcopy


def expect_block(call):
    try:
        call()
    except ValueError:
        return
    raise AssertionError("not blocked")


def act(t, m, after):
    t.clock += 1
    t.step(
        dict(
            member=m,
            actions=[dict(tool="terminal")],
            status="paused",
            turn_tokens=1000,
            before=t.current[m],
            after=after,
            visible={},
        )
    )
    return t.last_action[m]


def controls():
    report = {}
    task, _, es = history("B8")

    def before_change(c):
        return project(
            task,
            [e for e in es if e["cycle"] < c or e["cycle"] == c and e["kind"] != "organization"],
        )

    t = before_change(40)
    send = t.messages["F5"]["sent"]
    prod = t.events[send - 1]["source_event"]
    assert (
        t.events[prod - 1]["project_version"] == t.messages["F5"]["tree"]
        and t.events[prod - 1]["observed_time"] < t.events[send - 1]["event_time"]
    )
    report["produced_before_sent"] = ["Django-11400", prod, send, t.messages["F5"]["tree"]]
    assert not t.messages["F6"]["seen"] and t.pending("D") == ["F6"]
    report["sent_not_presented"] = ["Django-11400", "F6", "pending"]
    assert not t.can_pause("D") and "pause_D" not in alternatives(t, 1000000)
    t.seen("F6", "D", "fixture-response")
    assert t.can_pause("D")
    report["pause_guard"] = ["Django-11400", "blocked until simulated receipt"]
    t = before_change(39)
    t.stage("A", "C", "F5")
    expect_block(t.activate)
    assert t.work[t.package["A"]]["owner"] == "A"
    t.seen("F5", "C", "fixture-response")
    key = t.package["A"]
    t.activate()
    assert t.package["C"] == key and t.queue == ["C"] and t.work[key]["owner"] == "C"
    report["transfer_guard"] = ["Django-11400", "F5", "synthetic transfer after receipt", key]
    task, _, es = history("B5")
    t = project(task, [e for e in es if e["cycle"] <= 29])
    v = t.current["A"]
    a = act(t, "B", v)
    assert t.receipts("B", v, a, "adopted")
    proof = act(t, "B", v)
    act(t, "A", load_point("B5")[0].current["A"])
    assert not t.receipts("B", v, proof, "verified", tests=1)
    report["late_check"] = [
        "Matplotlib-26113",
        "injected one-test receipt",
        v,
        t.current["A"],
        "stale",
    ]
    t, left = load_point("B8")
    assert (
        t.before_finish(left) == ["B", "A"]
        and t.before_finish(1) == []
        and t.events[-1]["status"] == "abandoned"
    )
    report["finish_window"] = ["Django-11400", "F8", ["B", "A"], "explicit abandonment at 1 token"]
    t, left = load_point("B4")
    assert len(set(t.current[m] for m in t.package)) == 3
    old = deepcopy(t.current)
    assert all(not t.can_pause(m) for m in "BC")
    for option in alternatives(t, left).values():
        other = deepcopy(t)
        apply(other, option)
        assert other.current == old
    report["parallel_versions"] = ["SymPy-18763", "no automatic overwrite", old]
    t, left = load_point("B2")
    assert "B" in t.closed and "B" not in t.package
    src = act(t, "A", t.current["A"])
    t.receipts("A", t.current["A"], src, "verified", tests=2)
    t.close_package("A", len(t.events))
    assert not any(o["delta"].get("member") == "A" for o in alternatives(t, left).values())
    report["closed_work"] = ["Sphinx-9602", "B session closed", "A synthetic verified package"]
    for n in range(1, 5):
        positions = [
            dict(role=("implement" if i == 0 else "analyst"), scope=[], check="none", after=i)
            for i in range(n)
        ]
        raw = dict(positions=positions, channels="all", integrator=1, first=1)
        assert len(compile_opening(raw, t.task["requirements"])["plan"]["team"]) == n
        expect_block(lambda: compile_opening(dict(raw, integrator=n + 1), t.task["requirements"]))
    checks = {}
    for k in POINTS:
        t, left = load_point(k)
        a, b = [
            json.loads(decision_wire(t, left, c)["messages"][1]["content"]) for c in ("T0", "T1")
        ]
        assert a == {i: j for i, j in b.items() if i in a} and set(b) - set(a) == {
            "timeline",
            "unpublished",
            "pending",
            "finish_window",
        }
        for m in t.package:
            record = json.loads((SAVE / k / (m + ".json")).read_bytes())
            assert (
                record["state"]["candidate"]["tree"] == t.current[m]
                and not record["action_differences"]
            )
        for op in alternatives(t, left).values():
            d = deepcopy(t)
            dims = apply(d, op)
            assert bool(dims) != bool(op["delta"].get("schedule_only"))
            for m in d.package:
                view = d.routing(m)
                assert not set(view["direct"]) & ({m} | d.closed | d.suspended) and set(
                    view["direct"]
                ) <= set(d.package)
        checks[k] = dict(
            actors=len(t.package),
            events=len(t.events),
            options=list(a["operations"]),
            remaining=left,
        )
    return dict(controls=report, points=checks)


if __name__ == "__main__":
    out = controls()
    (ART / "controls.json").write_text(json.dumps(out, indent=2) + "\n")
    print(out["points"])
