"""Read only counters and exact handoff receipts from the exploratory branches."""

from collections import Counter
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/local-v341"
WORK = ROOT / "runs/local-v341p"


def load(p):
    return json.loads(p.read_bytes())


def report(arm):
    plan = load(ART / "paired-protocol.json")
    iid = plan["jobs"][0][0]
    path = WORK / "generation" / arm / iid
    totals = Counter()
    for f in path.glob("calls/*/*/response.json"):
        try:
            r = load(f)
        except json.JSONDecodeError:
            continue
        totals["calls"] += 1
        totals["tokens"] += r["usage"]["total_tokens"]
    stats = dict(usage=totals, terminal=None, official=None, correct_delivery=None)
    if not (path / "timeline.json").exists():
        return stats
    all_events = load(path / "timeline.json")
    cut = next(e["event_id"] for e in all_events if e["event_type"] == "resume")
    lead = all_events[cut - 1]["target"]
    events = all_events[cut:]
    actions = [e for e in events if e["event_type"] == "action" and e.get("requests")]
    stats.update(
        actions=dict(Counter(e["actor"] for e in actions)),
        events=dict(Counter(e["event_type"] for e in events)),
        initial_order=[e["actor"] for e in actions[: len(plan["order"])]],
        activation=[
            (e["event_id"], e["status"])
            for e in events
            if e["event_type"] in ("proposal", "transition")
        ],
    )
    seen = {e["target"]: e for e in all_events if e["event_type"] == "presented"}
    receipts = {e["target"] for e in events if e["event_type"] == "sdk_delivery"}
    messages = [e for e in events if e["event_type"] == "send"]
    stats["sends"] = len(messages)
    stats["sdk"] = sum(e["finding"] in receipts for e in messages)
    stats["in_request"] = sum(e["finding"] in seen for e in messages)
    stats["to_integrator"] = sum(e["target"] == lead and e["finding"] in seen for e in messages)
    stats["replies_in_request"] = [
        dict(finding=e["finding"], to=e["reply_to"], recipient=e["target"])
        for e in messages
        if e.get("reply_to") and e["finding"] in seen
    ]
    stats["applications"] = []
    for e in events:
        if e["event_type"] != "adopted":
            continue
        match = next(
            (
                x
                for x in events
                if x["event_type"] == "tree_match" and x["action"] == e["source_event"]
            ),
            None,
        )
        if not match:
            continue
        recv = seen[match["target"]]
        stats["applications"].append(
            dict(
                member=e["actor"],
                version=e["project_version"],
                fid=match["target"],
                at_integrator=e["actor"] == lead,
                after_receipt_actions=sum(
                    recv["event_id"] < a["event_id"] < e["event_id"] and a["actor"] == e["actor"]
                    for a in actions
                ),
                receipt_before_cut=recv["event_id"] < cut,
            )
        )
    # An opportunity is not a result. Count distinct version-recipient pairs once.
    from points_v341 import point

    t, _ = point(plan["point"])
    targets = {
        (x["recipient"], x["tree"]): f
        for f, x in t.messages.items()
        if x["patch"]
        and x["author"] == lead
        and x["recipient"] in t.package
        and t.current[lead] == x["tree"]
    }
    refs = {
        (x["recipient"], x["tree"]): [
            f
            for f, y in t.messages.items()
            if y["patch"]
            and y["recipient"] == x["recipient"]
            and y["tree"] == x["tree"]
            and y["author"] == lead
        ]
        for x in t.messages.values()
    }
    for msg in messages:
        if msg["actor"] == lead and msg.get("has_patch"):
            key = msg["target"], msg["project_version"]
            targets.setdefault(key, msg["finding"])
            refs.setdefault(key, []).append(msg["finding"])
    stats["feedback_windows"] = []
    for (member, version), fid in targets.items():
        receipt = min(
            (seen[f]["event_id"] for f in refs[member, version] if f in seen), default=None
        )

        def usable(a):
            return receipt and a["event_id"] > receipt and a["actor"] == member

        # Require a distinct dispatch, not the ordering of members within the same parallel turn.
        turn = next((a for a in actions if usable(a)), None)
        after = next(
            (
                a
                for a in actions
                if turn and a["actor"] == lead and a["event_time"] > turn["event_time"]
            ),
            None,
        )
        reply = any(e["to"] in refs[member, version] for e in stats["replies_in_request"])
        stats["feedback_windows"].append(
            dict(
                recipient=member,
                tree=version,
                receipt=receipt,
                recipient_opportunity=bool(turn),
                subsequent_integrator_opportunity=bool(after),
                linked_reply=reply,
            )
        )
    stats["feedback_n"] = len(targets)
    stats["feedback_both"] = sum(
        x["subsequent_integrator_opportunity"] for x in stats["feedback_windows"]
    )
    end = path / "terminal.json"
    if end.exists():
        final = load(end)
        assert final["checkpoint"] == plan["identity"]
        stats.update(
            terminal=final,
            token_gap=final["tokens"] - totals["tokens"],
            final_version_checks=sum(
                e["event_type"] == "verified"
                and e["project_version"] == final["tree"]
                and e["status"] == "current"
                for e in events
            ),
        )
        score = WORK / "scores" / arm / iid / "score.json"
        if score.exists():
            stats["official"] = load(score).get("resolved")
            if type(stats["official"]) is bool:
                stats["correct_delivery"] = bool(stats["official"] and final["finished"])
    return stats


if __name__ == "__main__":
    print(json.dumps({a: report(a) for a in ("KEEP", "ADAPT")}, indent=2))
