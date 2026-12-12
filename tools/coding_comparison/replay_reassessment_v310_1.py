"""Local one-step observer comparison. Do not simulate counterfactual model actions."""

from copy import deepcopy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proworksim.software_fit_reassessment_v310_1 import own_update_only
from run_live_fit_v310 import GEN, ARM, DEST, old


def negatives(a, b, outcome):
    for key in ["receipts", "pending", "findings"]:
        new = deepcopy(b)
        new["workload"][key].append("new")
        assert not own_update_only(a, new, outcome, None)
    assert not own_update_only(a, b, outcome, {"id": "new"})
    assert not own_update_only(a, dict(b, public_signal={"type": "incident"}), outcome, None)
    assert not own_update_only(a, b, dict(outcome, response=dict(ok=False)), None)
    assert not own_update_only(a, b, dict(outcome, decision=dict(action="run_tests")), None)
    assert not own_update_only(
        a, dict(b, possible_gaps=["overlapping investigation"]), outcome, None
    )
    assert not own_update_only(
        a, dict(b, previous_assessment={**b["previous_assessment"], "version": -1}), outcome, None
    )


def replay(ep):
    events = {
        e["opportunity"]: e["evidence"]["details"]
        for e in map(json.loads, (ep / "graph-history.jsonl").read_text().splitlines())
        if e["reason"] == "worker"
    }
    previous = None
    skipped = []
    for rec in map(json.loads, (ep / "fit.jsonl").read_text().splitlines()):
        p = rec["opportunity"]
        if not p:
            continue
        t = rec["step"]
        event = events[t]
        outcome = dict(decision=dict(action=event.get("action")), response=dict(ok=event.get("ok")))
        if own_update_only(previous, p, outcome, rec["new_observation"]):
            negatives(previous, p, outcome)
            decision = old.read(ep / "decisions" / f"{t:04}" / "decision.json")
            skipped.append(
                dict(
                    previous=previous["step"],
                    at=t,
                    action=event["action"],
                    actual=decision["status"],
                    tokens=decision["tokens"],
                )
            )
        previous = p
    return skipped


if __name__ == "__main__":
    report = {}
    for f in sorted((GEN / ARM).glob("*/generation-status.json")):
        if old.read(f)["status"] == "closed":
            report[f.parent.name] = replay(f.parent / "episode")
    print(report)
    if (DEST / "queue.json").exists():
        old.save(
            DEST / "reassessment-offline.json",
            dict(
                design="One-step gate replay only. No live treatment or savings inference.",
                negative_controls_per_hit=9,
                api_calls=0,
                tasks=report,
            ),
        )
