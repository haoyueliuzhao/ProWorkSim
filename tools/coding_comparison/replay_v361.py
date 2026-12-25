"""Read only v360 published events, without scores. Compare original tree identities."""

from types import SimpleNamespace
import json
import sys
from pathlib import Path
from proworksim_coding import work_product as wp

events = json.loads(
    (Path(sys.argv[1]) / "generation/D/sympy__sympy-21612/timeline.json").read_bytes()
)
ctx = SimpleNamespace(current={}, messages={}, emit=lambda *a, **kw: None)
copies = []
transfers = []
for e in events:
    if e["event_type"] == "produced" and e["actor"] == "A":
        ctx.current["A"] = e["project_version"]
    if (
        e["event_type"] == "partner_decision"
        and (args := e.get("arguments", {})).get("responsibility") == "implement"
    ):
        derived = wp.derive(
            dict(
                product="patch", requirement_refs=args["requirement_refs"], focus=args["objective"]
            )
        )
        assert derived["objective"] != args["objective"] and "patch" in derived["expected_output"]
        transfers.append(e["event_id"])
    if e["event_type"] == "send" and e["actor"] == "B" and e["has_patch"]:
        item = wp.separate(
            ctx,
            dict(
                tree=e["project_version"],
                recipient="A",
                message=e["claim"],
                patch="attachment",
                digest=e["artifact"],
            ),
            e["finding"],
        )
        assert e["claim"] == item["message"]
        if "patch" not in item:
            copies.append(e["finding"])
assert copies == ["F5", "F6", "F8", "F9"] and transfers == [269, 420]
print(
    json.dumps(
        dict(
            model_calls=0,
            scope="Published historical fields only. No resampled decisions.",
            patch_scope_controls=transfers,
            report_only=copies,
        ),
        indent=2,
    )
)
