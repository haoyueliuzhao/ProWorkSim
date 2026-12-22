"""Fixed raw historical arguments. Never infer a replacement ID or change old outcomes."""

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from blind_v3567 import OUT, DATA, read, calls, actions, save

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from proworksim_coding.runtime_contract import evidence_error, evidence_contract  # noqa: E402
from jsonschema import Draft7Validator  # noqa: E402


def replay():
    with (OUT.parent / "local-v3565-audit/tool_calls.csv").open() as f:
        rows = [
            r
            for r in csv.DictReader(f)
            if r["actor"] == "A" and r["arm"].startswith("B2") and r["kind"] == "decision"
        ]
    assert len(rows) == 55
    kept = []
    for d in sorted((DATA / "generation").glob("B2_*/*")):
        idx = calls(d)
        events = read(d / "timeline.json")
        for e in events:
            if e["event_type"] != "initial_assessment":
                continue
            payload = next(
                args
                for name, args in actions(events[e["action"] - 1], idx)
                if name == "record_evidence"
            )
            route = dict(independent_gate=True, evidence_arm="B2", source_ids=[e["source_event"]])
            assert not evidence_error(route, "record_evidence", payload)
            Draft7Validator(evidence_contract(route)["parameters"]).validate(payload)
            kept.append([d.name, d.parent.name, e["actor"], e["event_id"]])
    assert len(kept) == 47
    save(OUT / "first-replay.json", kept)
    print("retained", len(kept))
    outcomes = []
    dirs = {}
    for r in rows:
        d = DATA / "generation" / r["arm"] / r["task"]
        if d not in dirs:
            dirs[d] = calls(d)
        f = dirs[d][r["request"]]
        wire = read(f.with_name("request.json"))
        req = read(f)["choices"][0]["message"]["tool_calls"][0]
        assert req["id"] == r["tool_call_id"]
        args = json.loads(req["function"]["arguments"])
        state = json.loads(wire["messages"][-1]["content"].split("\n", 3)[2])
        choices = state.get("pending_comparison", []) + [
            "R" + str(x["id"]) for x in state.get("version_reviews", [])
        ]
        route = dict(independent_gate=False, pending_ids=choices)
        # Only the removed local source field is dropped for the field-level diagnostic.
        payload = {k: v for k, v in args.items() if k != "source"}
        err = evidence_error(route, "assess_finding", payload)
        spec = evidence_contract(route)
        assert bool(spec and Draft7Validator(spec["parameters"]).is_valid(payload)) == (not err)
        core = {
            k: v for k, v in args.items() if k in ("finding", "decision", "changed", "observation")
        }
        diagnostic = evidence_error(route, "assess_finding", core)
        outcomes.append(dict(id=req["id"], old=r["receipt"], error=err, core_only=diagnostic))
    print(
        Counter(x["core_only"]["error_code"] if x["core_only"] else "compatible" for x in outcomes)
    )
    save(OUT / "contract-replay.json", outcomes)
    print(Counter(x["error"]["error_code"] if x["error"] else "compatible" for x in outcomes))


if __name__ == "__main__":
    replay()
