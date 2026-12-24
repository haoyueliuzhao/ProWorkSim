"""Historical prefix reconstruction only. Do not load new results or invoke models."""

from collections import Counter
import json
from pathlib import Path
import sys

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
from proworksim_coding.owner_feedback import reactions  # noqa: E402
from proworksim_coding.review_focus import assessment, report_basis  # noqa: E402


def replay(root):
    plan = json.loads((CODE / "artifacts/local-v358r1/a.json").read_text())
    windows = []
    for iid in plan["tasks"]:
        events = json.loads((root / iid / "timeline.json").read_bytes())
        base = events[0]["project_version"]
        for e in events:
            if e["event_type"] != "decision_window":
                continue
            tree = e["pre_state"]["owner_tree"]
            n = e["pre_state"]["last_event"]
            assert n == e["event_id"] - 1
            prefix = events[:n]
            view = assessment(prefix, base, tree)
            seen = reactions(prefix)
            last = next(
                (
                    x
                    for x in reversed(prefix)
                    if x["event_type"] == "send"
                    and x["actor"] == "B"
                    and x.get("mode") in ("explicit", "automatic_finish")
                    and x["event_id"] in seen
                ),
                None,
            )
            windows.append(
                dict(
                    task=iid,
                    window=e["event_id"],
                    cue=view["cue"],
                    revisions_since_evidence=view[
                        "reassignments_without_subsequent_distinct_peer_check"
                    ],
                    prior_partner_tokens=view["partner_tokens_since_version"],
                    changed=view["owner_changed"],
                    checks={
                        m: view[k]["examples"]
                        for m, k in [("A", "owner_checks"), ("B", "peer_checks")]
                    },
                    latest_public_claim=report_basis(prefix, base, tree, last["event_id"])
                    if last
                    else None,
                )
            )
    return dict(
        source=root.parent.parent.name,
        tasks=len(plan["tasks"]),
        model_calls=0,
        counts=Counter(w["cue"] for w in windows),
        windows=windows,
    )


if __name__ == "__main__":
    print(json.dumps(replay(Path(sys.argv[1])), indent=2))
