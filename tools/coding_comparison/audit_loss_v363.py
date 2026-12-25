"""Three isolated post-hoc scores plus a reproducible, read-only audit of nine v363 trials."""

import hashlib
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from prepare_v363 import ART, PANEL, base, scorer  # noqa: E402

LABEL = "local-v363-loss-diagnostics"
ROOT = base.DATA / "runs/local-v363"
TESTS = {
    "early1": ("sympy__sympy-15875", "V124"),
    "early2": ("sympy__sympy-15875", "V220"),
    "prefix_only": ("django__django-11815", "V816"),
}


def read(p):
    return json.loads(p.read_bytes())


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def candidate(name):
    iid, version = TESTS[name]
    path = ROOT / "generation/D" / iid
    record = read(path / "organization.json")["registry"]["items"][version]
    digest = record["digest"]
    raw = (path / "patches" / (digest + ".diff")).read_bytes()
    assert record["author"] == "A" and sha(raw) == digest
    patch = raw.decode()
    if name == "prefix_only":
        assert patch == read(path / "prediction.json")["model_patch"]
        before = """+        return "%s['%s']" % (enum_class.__name__, self.value.name), imports"""
        after = """+        return "%s.%s['%s']" % (module, enum_class.__name__, self.value.name), imports"""
        assert patch.count(before) == 1
        # Drop the invalidated index header on the edited file only.
        lines = patch.replace(before, after).splitlines(keepends=True)
        assert lines[1].startswith("index ")
        patch = "".join(lines[:1] + lines[2:])
    return iid, patch, record


def score(name):
    iid, patch, _ = candidate(name)
    target = base.RUN / "generation" / LABEL / name / iid
    target.mkdir(parents=True, exist_ok=False)
    with (target / "prediction.json").open("x") as f:
        json.dump(
            dict(instance_id=iid, model_name_or_path="posthoc-diagnostic", model_patch=patch), f
        )
    scorer().score(iid, name, LABEL, LABEL, frozen_panel=PANEL)


def grade(folder):
    result = read(folder / "score.json")
    report = next(iter(read(next(folder.rglob("report.json"))).values()))
    assert result["resolved"] == report["resolved"]
    return {
        "code": result["resolved"],
        **{
            k: dict(passed=len(v["success"]), failed=v["failure"])
            for k, v in report["tests_status"].items()
            if k in ("FAIL_TO_PASS", "PASS_TO_PASS")
        },
    }


def diagnostic(name):
    iid, patch, record = candidate(name)
    locked = read(base.RUN / "generation" / LABEL / name / iid / "prediction.json")
    assert locked["model_patch"] == patch
    return dict(
        instance=iid,
        candidate=TESTS[name][1],
        source_tree=record["tree"],
        source_sha=record["digest"],
        diagnostic_sha=sha(patch.encode()),
        edited=name == "prefix_only",
        **grade(base.RUN / "scores" / LABEL / name / iid),
    )


def grep_loop(folder, events):
    ids = {}
    for f in (folder / "calls/A").glob("*/response.json"):
        obj = read(f)
        for c in obj["choices"][0]["message"].get("tool_calls") or ():
            if c["function"]["name"] != "terminal":
                continue
            command = json.loads(c["function"]["arguments"])["command"]
            if 'grep -n "assert Mod(3*i, 2)"' in command:
                ids[obj["id"]] = obj["usage"]["total_tokens"]
    rows = [e for e in events if e["event_type"] == "action" and ids.keys() & set(e["requests"])]
    assert len(rows) == len(ids)
    return dict(
        actions=[e["event_id"] for e in rows],
        tokens=sum(ids.values()),
        whole_turn_tokens=sum(e["tokens"] for e in rows),
        nonzero=sum(e["exit_codes"] == [1] for e in rows),
    )


def exposure(folder, events):
    """Match full OSA target strings against actual public worker state. Ignore assistant text."""
    expectations = []
    for e in events:
        if e["event_type"] != "pool_work":
            continue
        proposal = events[e["source_event"] - 1]
        if proposal["operation"] not in ("ADD_MEMBER", "REVISE_ASSIGNMENT"):
            continue
        item = next(
            x for x in events if x["event_type"] == "assigned" and x["target"] == e["assignment"]
        )
        predicted = item["definition"]["expected_output"]
        args = proposal["arguments"]
        assert any(a["expected_observation"] == predicted for a in args.get("assignments", [args]))
        expectations.append(
            dict(
                event=proposal["event_id"],
                assignment=e["assignment"],
                to=e["target"],
                prediction=predicted,
                first_visible={},
            )
        )
    order = {
        rid: e["event_id"] for e in events if e["event_type"] == "action" for rid in e["requests"]
    }
    first = {}
    for f in (folder / "calls").glob("*/*/response.json"):
        m = f.parents[1].name
        if m == "OSA":
            continue
        n = order.get(read(f)["id"])
        if not n:
            continue
        msg = read(f.with_name("request.json"))["messages"][-1]["content"]
        if not isinstance(msg, str) or not msg.startswith("CURRENT ORGANIZATION\n"):
            continue
        state = json.loads(msg.split("\n", 3)[2])
        team = state.get("team_work", {})
        if m != "A" and (m not in first or n < first[m]["event"]):
            first[m] = dict(
                event=n,
                includes_target="expected_output" in state["assignment"],
                team_visible=bool(team),
            )
        for item in expectations:
            target = item["to"]
            if n <= item["event"]:
                continue
            if team.get(target, {}).get("expected_output") == item["prediction"] or (
                target == m and state["assignment"].get("expected_output") == item["prediction"]
            ):
                prev = item["first_visible"]
                prev[m] = min(n, prev.get(m, n))
    return dict(initial=first, expectations=expectations)


def audit():
    from collections import Counter

    data = read(ROOT / "metrics.json")
    passed = {
        k: {r["instance"] for r in data["rows"] if r["arm"] == k and r["success"]}
        for k in ("S", "F3", "D")
    }
    losses = passed["S"] - passed["D"]
    assert losses == {"django__django-11815", "sympy__sympy-15599", "sympy__sympy-15875"}
    exposures = {}
    unreturned = Counter()
    diagnostics = {k: diagnostic(k) for k in TESTS}
    panel = []
    for r in data["rows"]:
        iid, arm = r["instance"], r["arm"]
        folder = ROOT / "generation" / arm / iid
        events = read(folder / "timeline.json")
        if arm == "D":
            exposures[iid] = exposure(folder, events)
            unreturned.update(
                e["reason"]
                for e in events
                if e["event_type"] == "assignment_result" and e["status"] == "unreturned"
            )
        if iid not in losses:
            continue
        res = grade(ROOT / "scores" / arm / iid)
        assert r["balanced"] and r["code"] == res["code"] and r["delivery"]
        changes = [e for e in events if e["event_type"] == "produced" and e["actor"] == "A"]
        row = dict(
            instance=iid,
            arm=arm,
            delivery=r["delivery"],
            **res,
            usage=r["usage"],
            remaining=5000000 - r["usage"]["total"],
            peak=r["peak"],
            roster=r["roster"],
            owner_actions=sum(e["actor"] == "A" and e["event_type"] == "action" for e in events),
            owner_tree_changes={e["event_id"]: e["project_version"] for e in changes},
            decisions=r["decisions"],
            routes={
                e["event_id"]: e["arguments"]["delivery"]
                for e in events
                if e["event_type"] == "partner_decision"
                and e["status"] == "accepted"
                and e["operation"] == "ROUTE"
            },
            rejected_windows=[
                e["event_id"]
                for e in events
                if e["event_type"] == "organization_result" and e["status"] == "rejected"
            ],
            observed=r["presented"],
            sent=r["sent"],
            adoption_tool=r["applied"],
            terminal_tree=read(folder / "terminal.json")["tree"],
        )
        if arm == "D" and iid.endswith("-15599"):
            row["repeated_grep"] = grep_loop(folder, events)
        panel.append(row)
    totals = {
        k: {
            q: sum(r["usage"].get(q, 0) for r in panel if r["arm"] == k)
            for q in ("inputs", "outputs", "total", "A", "B", "C", "D", "OSA")
        }
        for k in passed
    }
    output = dict(
        selection="S success, D failure. Post hoc diagnostics excluded from all formal outcomes.",
        summary=data["summary"],
        paired=data["paired"],
        unreturned_all_dynamic_by_cause=unreturned,
        totals_selected=totals,
        diagnostics=diagnostics,
        actual_worker_exposure=exposures,
        trials=panel,
    )
    (ART / "loss-audit.json").write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n")
    print(totals, unreturned)
    print(next(r["repeated_grep"] for r in panel if "repeated_grep" in r))


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["audit"]:
        audit()
    else:
        score(sys.argv[1])
