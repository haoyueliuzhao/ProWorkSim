"""Read closed runs only; use published source trees, not the number of sends."""

from collections import Counter
from pathlib import Path
import sys
import json
from compare_v360 import detail, read

TASK = "sympy__sympy-21612"


def audit(root):
    d = root / "generation/D" / TASK
    events = read(d / "timeline.json")
    term = read(d / "terminal.json")
    score = detail(root, TASK)
    assert score["code"] is not None and score["reconciled"]
    products = Counter()
    owner_versions = set()
    returned = set()
    copies = []
    first_seen = []
    rejected = []
    for e in events:
        event = e["event_id"]
        if e["event_type"] == "produced" and e["actor"] == "A":
            owner_versions.add(e["project_version"])
        if e["event_type"] == "partner_decision" and e["status"] == "invalid":
            rejected.append(dict(event=event, attempt=e["attempt"], reason=e["error"][:100]))
        if e["event_type"] == "partner_reassigned" and e["status"] == "scheduled":
            args = events[e["source_event"] - 1].get("arguments", {})
            products[args.get("product", args.get("responsibility", "unspecified"))] += 1
        if e["event_type"] == "send" and e["actor"] == "B" and e.get("has_patch"):
            tree = e["project_version"]
            row = dict(event=event, tree=tree, finding=e["finding"])
            if tree in owner_versions or tree in returned:
                copies.append(row)
            else:
                first_seen.append(row)
            returned.add(tree)
    score.update(
        products=products,
        returned_known_trees=copies,
        first_distinct_returns=first_seen,
        report_only=[e["finding"] for e in events if e["event_type"] == "attachment_reused"],
        invalid_attempts=rejected,
        submitted_tree=term["tree"],
        published_paths=[
            s.split(" b/", 1)[-1]
            for s in read(d / "prediction.json")["model_patch"].splitlines()
            if s.startswith("diff --git ")
        ],
    )
    return score


if __name__ == "__main__":
    print(
        json.dumps(
            {v: audit(Path(sys.argv[1]) / ("local-" + v)) for v in ("v360", "v361")}, indent=2
        )
    )
