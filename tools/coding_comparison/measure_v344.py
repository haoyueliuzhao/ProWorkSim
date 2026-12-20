"""Outcome and transfer measures. Never treat an unknown endpoint as a failed patch."""

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(p):
    return json.loads(p.read_bytes())


def measure(root):
    summary = read(root / "summary.json")
    rows = []
    for x in summary:
        iid, arm = x["task"], x["arm"]
        folder = root / "generation" / arm / iid
        org = folder / "organization.json"
        trace = folder / "timeline.json"
        events = read(trace) if trace.exists() else []
        end = x["terminal"]
        cost = end.get("tokens")
        if cost is None:
            cost = sum(
                read(p)["usage"]["total_tokens"] for p in folder.glob("calls/*/*/response.json")
            )
        payload = read(org) if org.exists() else {}
        deps = payload.get("dependencies", [])
        start = max([e["event_id"] for e in events if e["event_type"] == "resume"] or [0])
        actions = events[start:]
        snapshots = [e for e in events if e["event_type"] == "opening"]
        decisions = [e for e in actions if e["event_type"] == "assessment"]
        rows.append(
            dict(
                task=iid,
                arm=arm,
                code=x["score"].get("resolved"),
                finished=end.get("finished"),
                correct=x["correct_delivery"],
                termination=end.get("termination"),
                tokens=cost,
                opening=snapshots[0]["graph"] if snapshots else None,
                fallback=any(e["event_type"] == "opening_fallback" for e in events),
                decisions=Counter(
                    e.get("decision", {}).get("action", "invalid") for e in decisions
                ),
                dimensions=Counter(
                    d
                    for e in actions
                    if e["event_type"] == "proposal"
                    for d in e.get("structural", [])
                ),
                transitions=Counter(
                    e["status"] for e in actions if e["event_type"] == "transition"
                ),
                step_receipts=[z["steps"] for z in deps if z["resolved"]],
                dependency_count=len(deps),
                contributions=payload.get("contributions", {}),
                new_products=sum(e["event_type"] == "produced" for e in actions),
                applications=sum(e["event_type"] == "adopted" for e in actions),
            )
        )
    totals = {}
    for arm in sorted({x["arm"] for x in rows}):
        group = [x for x in rows if x["arm"] == arm]
        n = sum(x["correct"] is True for x in group)
        tokens = sum(x["tokens"] for x in group)
        steps = [s for x in group for s in x["step_receipts"]]
        denominator = sum(x["dependency_count"] for x in group)
        totals[arm] = dict(
            n=len(group),
            code=sum(x["code"] is True for x in group),
            correct=n,
            unknown=sum(x["correct"] is None for x in group),
            finished=sum(x["finished"] is True for x in group),
            total_tokens=tokens,
            average_tokens=tokens / len(group),
            tokens_per_correct=tokens / n if n else None,
            dependencies=denominator,
            resolved=len(steps),
            adpr_proxy=len(steps) / denominator if denominator else None,
            drs_steps=steps,
        )
    return dict(
        groups=totals,
        rows=rows,
        scope="Counts use planned denominators. Transfer measures include inherited dependencies for paired continuations. Endpoints are separate from these proxies.",
    )


if __name__ == "__main__":
    for version in ("v344", "v345"):
        root = ROOT / "runs" / ("local-" + version)
        if (root / "summary.json").exists():
            print(json.dumps(measure(root)["groups"]))
