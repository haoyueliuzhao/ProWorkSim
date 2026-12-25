"""Matched reports only; neither results nor historical calls enter inference."""

from collections import Counter
import json
from pathlib import Path
import sys
from compare_v359 import observe, read


def detail(root, task):
    metrics = observe(root, task)
    d = root / "generation/D" / task
    ev = read(d / "timeline.json", [])

    def rows(name):
        return [e for e in ev if e["event_type"] == name]

    recoveries = rows("owner_recovery")

    def next_action(e, member):
        return next(
            (
                x["event_id"]
                for x in ev[e["event_id"] :]
                if x["actor"] == member and x["event_type"] == "action" and x.get("requests")
            ),
            None,
        )

    metrics.update(
        termination=read(d / "terminal.json", {}).get("termination"),
        incidents=[
            {
                k: e[k]
                for k in (
                    "event_id",
                    "actor",
                    "source_event",
                    "status",
                    "module",
                    "requested_tools",
                    "empty_arguments",
                )
                if k in e
            }
            for e in rows("execution_incident")
        ],
        windows=Counter(k for e in rows("decision_window") for k in e["kinds"]),
        decisions=Counter(
            e["operation"] if e["status"] == "accepted" else "invalid"
            for e in rows("partner_decision")
        ),
        corrections=Counter(e["status"] for e in rows("partner_decision") if e["attempt"] == 2),
        recoveries=[(e["event_id"], next_action(e, "A")) for e in recoveries],
        handoffs=[(e["event_id"], next_action(e, "B")) for e in rows("implementation_handoff")],
        execution=Counter(e.get("operation", e["status"]) for e in rows("organization_result")),
    )
    return metrics


def compare(root):
    plan = read(Path(__file__).resolve().parents[2] / "artifacts/local-v360/protocol.json")
    result = {}
    for iid, arm in plan["jobs"]:
        assert arm == "D"
        result[iid] = {label: detail(root / ("local-" + label), iid) for label in ("v359", "v360")}
    assert len(result) == 4
    summary = {}
    for label in ("v359", "v360"):
        data = [pair[label] for pair in result.values()]
        if all(d["code"] is not None and d["reconciled"] for d in data):
            totals = {
                k: sum(d[k] for d in data) for k in ("correct", "code", "nonempty_finish", "tokens")
            }
            totals["mean_tokens"] = totals["tokens"] / 4
            summary[label] = totals
    return dict(summary=summary, rows=result)


if __name__ == "__main__":
    print(json.dumps(compare(Path(sys.argv[1])), indent=2))
