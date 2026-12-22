"""Read completed events without changing the frozen prompt or active model protocol."""

from pathlib import Path
import json
from measure_v351 import load

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT.parent / "ProWorkSim/runs/local-v356r9a"


def trace(d):
    events = load(d / "timeline.json") or []

    def later(e, name, actor):
        return next(
            (
                a
                for a in events
                if a["event_id"] > e["event_id"]
                and a["event_type"] == name
                and a["actor"] == actor
                and a["organization_version"] == e["organization_version"]
            ),
            None,
        )

    rows = []
    requests = {}
    for e in events:
        if e["event_type"] != "partner_reassigned":
            continue
        signal = later(e, "assignment_presented", "B")
        if signal and not requests:
            for f in d.glob("calls/B/*/response.json"):
                requests[load(f)["id"]] = f.with_name("request.json")
        path = requests.get(signal["request"]) if signal else None
        assigned = None
        if path:
            msg = load(path)["messages"][-1]["content"]
            state = json.loads(msg.split("\n", 3)[2])
            assigned = (
                state["assignment"] == e["assignment"]
                and state["organization_version"] == e["organization_version"]
            )
        rows.append(
            dict(
                source=e["event_id"],
                version=e["organization_version"],
                version_presented=signal["event_id"] if signal else None,
                exact_assignment_in_model_request=assigned,
                report_after=(later(e, "send", "B") or {}).get("event_id"),
                check_after=(later(e, "artifact_review", "B") or {}).get("event_id"),
            )
        )
    return rows


def smoke():
    d = RUN / "probe"
    results = load(d / "result.json")
    events = load(d / "D/timeline.json")
    summary = dict(
        model_calls={},
        tokens=results["model_tokens"],
        scripted_peer=True,
        received_by_A=results["received_by_A"],
        received_by_B=results["received_by_B"],
        candidate_specific_probe=results["new_question_seen"],
        decisions=[
            {
                k: e[k]
                for k in ("event_id", "operation", "arguments", "attempt", "status", "sources")
            }
            for e in events
            if e["event_type"] == "partner_decision"
        ],
        handoff=trace(d / "D"),
        retired=[e["event_id"] for e in events if e["event_type"] == "partner_retired"],
    )
    for p in sorted(d.glob("calls/*/*/response.json")):
        r = load(p)
        summary["model_calls"][r["id"]] = dict(
            role=p.parents[1].name, tokens=r["usage"]["total_tokens"]
        )
    assert sum(v["tokens"] for v in summary["model_calls"].values()) == summary["tokens"]
    return summary


if __name__ == "__main__":
    print(
        json.dumps(
            dict(
                probe=smoke(),
                D={
                    d.name: trace(d)
                    for d in (RUN / "generation/D").glob("*")
                    if (d / "terminal.json").exists()
                },
            ),
            indent=2,
        )
    )
