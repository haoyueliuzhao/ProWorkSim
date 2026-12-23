"""Report owner reaction ordering and phase-specific exposure without replaying the model."""

import json
from pathlib import Path
from collections import Counter
from measure_v351 import load
from measure_v3569 import measure
from audit_handoff_v3569 import trace

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/local-v35610"
RUN = ROOT.parent / "ProWorkSim/runs/local-v356r10"


def windows(events):
    rows = []
    for window in events:
        if window["event_type"] != "feedback_window":
            continue
        for row in window["sources"]:
            source = row["event"]
            kind = row["kind"]
            reaction = row["response"]
            if kind in ("report", "review"):
                shown = events[reaction["presentation"] - 1]
                actor = events[reaction["action"] - 1]
                assert actor["actor"] == "A" and shown["actor"] == "A"
                assert source == shown["source_event"] and shown["request"] in actor["requests"]
                assert (
                    source < min(shown["event_id"], actor["event_id"])
                    and max(shown["event_id"], actor["event_id"]) < window["event_id"]
                )
            if kind == "first_published_source":
                assert window["source_files"] and window["available_candidate"]
            rows.append(
                dict(
                    event=window["event_id"],
                    kind=kind,
                    trigger=source,
                    response=reaction,
                    patch=window["available_candidate"],
                )
            )
    assert sum(r["kind"] == "first_published_source" for r in rows) <= 1
    return rows


def describe(d, script=False):
    events = load(d / "timeline.json") or []
    errors = [
        dict(event=e["event_id"], field=e["field"], request=e["request"])
        for e in events
        if e["event_type"] == "public_test_arguments" and e["status"] == "rejected"
    ]
    return dict(
        windows=windows(events),
        decisions=[
            dict(
                event=e["event_id"],
                operation=e["operation"],
                status=e["status"],
                sources=e["sources"],
                args=e.get("arguments"),
            )
            for e in events
            if e["event_type"] == "partner_decision"
        ],
        assignments=[] if script else trace(d),
        tests_rejected=errors,
        comparison_status=Counter(
            e["status"] for e in events if e["event_type"] == "artifact_review"
        ),
    )


def report():
    plan = load(ART / "protocol.json")
    scores = measure(RUN, plan)
    observations = {}
    for r in scores["rows"]:
        d = RUN / "generation" / r["group"] / r["task"]
        if not (d / "terminal.json").exists():
            continue
        assert r["accounted"]
        observations.setdefault(r["task"], {})[r["group"]] = describe(d)
    return dict(scores=scores, observations=observations)


if __name__ == "__main__":
    print(json.dumps(report(), ensure_ascii=False, indent=2))
