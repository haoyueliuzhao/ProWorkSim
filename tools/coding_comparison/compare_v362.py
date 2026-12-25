"""Closed-run audit: model-visible incidents, alternate work and actual test receipts."""

import json
import sys
from pathlib import Path
from collections import Counter

from compare_v361 import TASK, audit, read


def measured(root):
    summary = audit(root)
    d = root / "generation/D" / TASK
    events = read(d / "timeline.json")
    requests = {}
    for f in (d / "calls/OSA").glob("*/response.json"):
        response = read(f)
        if response.get("id"):
            requests[response["id"]] = json.loads(
                read(f.with_name("request.json"))["messages"][1]["content"]
            )
    observed = Counter()
    corrections = []
    peer_checks = []
    decisions = []
    faults = []
    for e in events:
        n = e["event_id"]
        if e["event_type"] == "execution_incident" and e.get("public_test"):
            faults.append(dict(event=n, **e["public_test"]))
        if e["event_type"] == "artifact_review":
            check = e["result"]
            peer_checks.append(
                dict(
                    event=n,
                    target=check["target"],
                    status=check["status"],
                    cases=check.get("tests"),
                    baseline=(check.get("reference") or {}).get("status"),
                )
            )
        if e["event_type"] == "partner_decision":
            data = requests[e["request"]]
            seen = {x["event"] for x in data.get("recent_test_setup_failures", [])}
            observed.update(seen)
            decisions.append(
                dict(
                    event=n,
                    operation=e.get("operation"),
                    status=e["status"],
                    product=(e.get("arguments") or {}).get("product"),
                    setup_events=sorted(seen),
                )
            )
            if e.get("error", "").startswith("Repeated "):
                corrections.append(n)
    for error in faults:
        error["shown_to_osa_requests"] = observed[error["event"]]
    summary.update(
        public_setup_errors=faults,
        peer_checks_detail=peer_checks,
        repeated_work_interventions=corrections,
        decision_log=decisions,
        total_requests=sum(1 for _ in d.glob("calls/*/*/response.json")),
    )
    return summary


if __name__ == "__main__":
    root = Path(sys.argv[1])
    print(json.dumps({v: measured(root / ("local-" + v)) for v in ("v361", "v362")}, indent=2))
