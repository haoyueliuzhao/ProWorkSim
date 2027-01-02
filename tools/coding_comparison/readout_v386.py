"""Derive lineage from real prompt receipts. No automatic semantic credit."""

from collections import Counter
import json
from native_v386 import LOCK, r, read
from observe_v385 import trace
from proworksim_coding.run_evidence import view
from types import SimpleNamespace


def inspect(d, group, score):
    term = read(d / "terminal.json")
    ev = read(d / "timeline.json")
    v = trace(d, group)
    # Compare each serialized view with the corresponding immutable historical prefix.
    by_tree = {term["tree"]}
    views = Counter()
    issues = []
    for f in d.glob("calls/*/*/request.json"):
        actor = f.parent.parent.name
        wire = read(f)
        if actor not in ("OSA", "A"):
            continue
        if actor == "OSA":
            state = json.loads(wire["messages"][1]["content"])
        else:
            if not wire.get("tools"):
                continue

            def content(m):
                s = m.get("content", "")
                return s if isinstance(s, str) else "\n".join(x.get("text", "") for x in s or [])

            candidates = [
                content(x)
                for x in wire["messages"]
                if x["role"] == "user" and content(x).startswith("CURRENT ORGANIZATION\n")
            ]
            if not candidates:
                continue
            state = json.loads(candidates[-1].splitlines()[2])
        snap = state.get("execution_evidence")
        if not snap:
            issues.append([actor, f.parent.name, "missing_view"])
            continue
        revision = snap["revision"]
        tree = state["owner_tree"] if actor == "OSA" else state["current_tree"]
        by_tree.add(tree)
        expected = view(SimpleNamespace(events=ev[:revision], current={"A": tree}), actor)
        if expected != snap or revision != state["graph_revision"]:
            issues.append([actor, f.parent.name, "view_mismatch"])
        views[actor] += 1
    links = {}
    for key, a in v["assigned"].items():
        runs = [x for x in ev if x["event_type"] == "test_evidence" and x["work_package"] == key]
        reports = []
        for x in v["findings"]:
            if x["kind"] != "send" or x["assignment"] != key:
                continue
            verifications = [
                z
                for z in ev
                if z["event_type"] == "test_run"
                and z["actor"] == "A"
                and z["project_version"] == term["tree"]
                and any(n < z["event_id"] for n in x["applied"])
            ]
            reports.append(
                dict(
                    material=x["ref"],
                    source=x["event"],
                    sender_tree=x["tree"],
                    presented=x["presented"],
                    applied=x["applied"],
                    later_final_runs=[(z["event_id"], z["status"]) for z in verifications],
                    semantic_use=None,
                    related_verification=None,
                )
            )
        links[key] = dict(
            gap=a["gap"],
            question=a["question"],
            target=a["target"],
            actor=a["actor"],
            actions=len(a["actions"]),
            return_states=a["results"],
            test_evidence=[(x["event_id"], x["source_event"], x["project_version"]) for x in runs],
            reports=reports,
        )
    return dict(
        tokens=v["tokens"],
        submitted=term["finished"] and term["explicit_finish"] and not term["empty_candidate"],
        code=read(score)["resolved"] if score.exists() else None,
        revision_checks=views,
        mismatches=issues,
        execution=Counter(x["status"] for x in ev if x["event_type"] == "test_run"),
        views_of_trees=len(by_tree),
        assignments=links,
    )


if __name__ == "__main__":
    cfg = read(LOCK)
    out = r.CODE / "runs/v386/lineage"
    out.mkdir(exist_ok=True)
    for stage, seq in cfg["blocks"].items():
        base = r.DATA / f"runs/local-v386{stage}1"
        for iid, arm in seq:
            d = base / "generation" / arm / iid
            dst = out / (cfg["pro"][iid]["code"] + "-" + arm + ".json")
            score = base / "scores" / arm / iid / "score.json"
            if dst.exists() or not (d / "arm.json").exists() or not score.exists():
                continue
            data = inspect(d, arm.split("-")[0], score)
            r.write(dst, data)
            print(dst.stem, data["revision_checks"], len(data["mismatches"]))
