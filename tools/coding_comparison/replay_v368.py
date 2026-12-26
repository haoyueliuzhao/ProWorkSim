"""Prefix-only controls. No terminal score, hidden test, held-out task or inference access."""

from types import SimpleNamespace
import json
from native_v367 import r
from proworksim_coding import closure, runtime_contract


def load(iid, m="D1"):
    # Use only the archived worker inputs, events and snapshot manifests up to a chosen event.
    folder = r.DATA / f"runs/local-v367r2/combined/generation/{m}/django__django-{iid}"
    events = r.read(folder / "timeline.json")
    registry = r.read(folder / "organization.json")["registry"]["items"]
    requests = {r.read(f)["id"]: f for f in folder.glob("calls/A/*/response.json")}

    def point(n):
        e = events[n - 1]
        assert e["actor"] == "A" and e["event_type"] == "action"
        f = requests[e["requests"][-1]]
        w = r.read(f.with_name("request.json"))
        s = json.loads(w["messages"][-1]["content"].split("\n", 3)[2])
        past = events[: n - 1]
        t = SimpleNamespace(
            events=past,
            registry=dict(items={k: x for k, x in registry.items() if x["created"] < n}),
            current={"A": s["current_tree"]},
            task=dict(
                base_tree=events[0]["project_version"],
                sfd="pool",
                pool="D",
                requirements=s["public_quotes"],
            ),
            package={"A": e["work_package"]},
            messages={},
            last_action={"A": 1},
        )
        route = dict(
            audit_phase=r.read(f.with_name("prompt.json"))["phase"],
            final_choice=s["coordination"].get("delivery_phase") == "last_opportunity",
        )
        cap = s["capabilities"]
        guide = closure.compile_view(t, "A", s, route, [])
        s["capabilities"] = cap
        assert guide.count("Current objective:") == 1
        return s, guide, t, r.read(f)

    return events, point


def replay():
    out = {}
    es, point = load(13551)
    evidence = []
    for n in [910, 944]:
        state, g, t, _ = point(n)
        row = state["evidence_board"]["open_failures"][0]
        assert row["event"] == 901 and state["primary_goal"] == "repair"
        evidence.append([n, row["applicability"], row["changed_files"]])
    assert evidence[0][1] == "same_snapshot" and evidence[1][1] == "auxiliary_only"
    out["13551"] = evidence
    es, point = load(14007)
    n = next(e["event_id"] for e in es[559:] if e["event_type"] == "action" and e["actor"] == "A")
    row = point(n)[0]["evidence_board"]
    assert row["current_checks"][0]["signal"] == "passed_to_passed" and row.get("coverage_limit")
    out["14007"] = row["current_checks"][0]
    es, point = load(15695)
    state, g, t, _ = point(165)
    assert state["primary_goal"] == "implement" and closure.GOALS["challenge"] not in g
    decisions = {}
    for e in es:
        if e["event_type"] == "assignment_result" and e["reason"] == "reassigned":
            t.package[e["actor"]] = e["work_package"]
            t.events = es[: e["event_id"] - 1]
            decisions[e["work_package"]] = closure.activity(t, e["actor"])
    assert len(decisions) == 6
    out["15695"] = dict(event=165, primary=state["primary_goal"], old_reassignments=decisions)
    es, point = load(13023)
    a, b = [es[i - 1] for i in (145, 181)]
    assert a["invocation"] == b["invocation"] and a["project_version"] == b["project_version"]
    s, _, t, _ = point(
        next(e["event_id"] for e in es[181:] if e["event_type"] == "action" and e["actor"] == "A")
    )
    checks = s["evidence_board"]["current_checks"]
    assert (
        len(checks) == 1 and checks[0]["signal"] == "passed_to_passed" and checks[0]["cases"] == 388
    )
    out["13023"] = dict(events=[145, 181], unique=checks, coverage="not established")
    _, point = load(11999, "S")
    s, _, _, response = point(837)
    assert runtime_contract.retry_empty_choice(response, s["capabilities"])
    _, point = load(15695, "S")
    s, _, _, decline = point(794)
    assert not runtime_contract.retry_empty_choice(decline, s["capabilities"])
    out["11999"] = dict(
        blank_eligible=True, explicit_decline_eligible=False, synthetic_success_not_scored=True
    )
    r.write(
        r.CODE / "artifacts/local-v368/replay.json",
        dict(source="v367", inference_calls=0, controls=out),
    )
    print(list(out))


if __name__ == "__main__":
    replay()
