"""Read-only, post-run mechanism audit. No prompts, scores or decisions are rewritten."""

import json
import sys
from collections import Counter
from pathlib import Path

CODE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CODE / "src"))
from proworksim_coding.owner_feedback import reactions  # noqa: E402
from proworksim_coding.review_focus import receipt_kind  # noqa: E402


def summarize(events, base):
    """Distinguish test direction, exposure and subsequent edits. No causal inference."""
    received = reactions(events)
    reviews = []
    for e in events:
        if e["event_type"] != "artifact_review" or e["actor"] != "B":
            continue
        n = e["event_id"]
        tree = e["project_version"]
        owner = received.get(n)
        next_edit = None
        if owner:
            next_edit = next(
                (
                    x["event_id"]
                    for x in events
                    if x["actor"] == "A"
                    and x["event_type"] == "produced"
                    and x["event_id"] > owner["action"]
                ),
                None,
            )
        reviews.append(
            dict(
                event=n,
                finding=e["target"],
                kind=receipt_kind(e, base, tree),
                owner_response=owner["action"] if owner else None,
                owner_tree_after_response_matches=owner["tree"] == tree if owner else None,
                later_owner_edit=next_edit,
            )
        )
    return reviews


def audit(folder, base):
    events = json.loads((folder / "timeline.json").read_bytes())
    requests = {
        e["request"]: e
        for e in events
        if e["event_type"] in ("partner_decision", "assignment_presented") and e.get("request")
    }
    snapshots = set()
    decisions = Counter()
    for member in ("B", "OSA"):
        for path in (folder / "calls" / member).glob("*/response.json"):
            response = json.loads(path.read_bytes())
            e = requests.get(response["id"])
            if not e:
                continue
            if member == "OSA" and e.get("attempt", 1) != 1:
                continue
            messages = json.loads(path.with_name("request.json").read_bytes())["messages"]
            if member == "OSA":
                state = json.loads(messages[1]["content"])
                cue = state.get("review", {}).get("cue", "not_offered")
                decisions[(cue, e["operation"] if e["status"] == "accepted" else "invalid")] += 1
            else:
                state = json.loads(messages[-1]["content"].split("\n", 3)[2])
                fid = state.get("candidate_review", {}).get("finding")
                if fid:
                    local = json.loads(messages[-2]["content"].split("\n", 1)[1])
                    tree = state["target_snapshot"]
                    if (
                        local.get("review_targets", {}).get(fid, {}).get("tree") == tree
                        or state.get("current_tree") == tree
                    ):
                        snapshots.add(tree)
    return dict(
        challenge_versions=len(snapshots),
        first_choices=[
            dict(cue=c, operation=o, count=n) for (c, o), n in sorted(decisions.items())
        ],
        review_events=summarize(events, base),
    )


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    plan = json.loads((CODE / "artifacts/local-v358r2" / (folder.name[-1] + ".json")).read_text())
    merged = folder.parent.name == "local-v358r2fix" and folder.name in ("a", "b")
    if merged and not (folder / "metrics.json").is_file():
        raise ValueError("recovery panel has not finished aggregation")
    if not merged and folder.name != "local-" + plan["profile"]:
        raise ValueError("wrong batch")
    panel = json.loads((CODE / plan["panel"]).read_text())
    bases = {r["instance_id"]: r["base_tree"] for r in panel["rows"]}
    rows = []
    for iid, arm in plan["jobs"]:
        if arm not in ("D", "F"):
            continue
        d = folder / "generation" / arm / iid
        data = audit(d, bases[iid]) if (d / "terminal.json").is_file() else None
        rows.append(dict(task=iid, arm=arm, completed_audit=data))
    print(json.dumps(rows, indent=2))
