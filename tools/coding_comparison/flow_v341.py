"""Read only counters and exact handoff receipts from the exploratory branches."""

from collections import Counter
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/local-v341"
WORK = ROOT / "runs/local-v341p"


def load(p):
    return json.loads(p.read_bytes())


def application_audit(path, events, seen):
    """Reconcile the frozen log separately. No heuristic rewriting of source events."""
    import hashlib
    from proworksim_coding.application import applied_snapshot

    matches = [e for e in events if e["event_type"] == "tree_match"]
    proofs = []
    for match in matches:
        actor = match["actor"]
        snapshot = next(
            (
                x
                for x in events
                if x["event_type"] == "private_snapshot"
                and x["actor"] == actor
                and x["project_version"] == match["project_version"]
                and x["event_id"] > match["event_id"]
            ),
            None,
        )
        if not snapshot:
            continue
        digest = snapshot["digest"]
        if (
            hashlib.sha256((path / "patches" / (digest + ".diff")).read_bytes()).hexdigest()
            != digest
        ):
            continue
        operation = next(x for x in events if x["event_id"] == match["action"])
        if operation["tools"] != ["terminal"]:
            continue
        calls = path / "calls" / actor
        for f in calls.glob("*/response.json"):
            try:
                res = load(f)
            except json.JSONDecodeError:
                continue
            if res["id"] not in operation["requests"]:
                continue
            commands = res["choices"][0]["message"].get("tool_calls") or []
            if len(commands) != 1 or commands[0]["function"]["name"] != "terminal":
                continue
            cmd = json.loads(commands[0]["function"]["arguments"])["command"]
            if applied_snapshot(cmd) != digest:
                continue
            tool_id = commands[0]["id"]
            confirmed = False
            for q in calls.glob("*/request.json"):
                try:
                    messages = load(q)["messages"]
                except json.JSONDecodeError:
                    continue
                if any(
                    m["role"] == "tool"
                    and m.get("tool_call_id") == tool_id
                    and "[Command finished with exit code 0]" in str(m["content"])
                    for m in messages
                ):
                    confirmed = True
                    break
            if confirmed:
                proofs.append(
                    dict(
                        member=actor,
                        fid=match["target"],
                        action=match["action"],
                        receipt=seen[match["target"]]["event_id"],
                        tree=match["project_version"],
                        digest=digest,
                        tool_id=tool_id,
                        stderr_redirect=cmd.endswith("2>&1"),
                        turns_after_cut=sum(
                            1
                            for e in events
                            if e["event_type"] == "action"
                            and e["actor"] == actor
                            and e["event_id"] <= match["action"]
                        ),
                    )
                )
    return proofs


def report(arm, *, protocol=ART / "paired-protocol.json", work=WORK):
    plan = load(protocol)
    iid = plan["jobs"][0][0]
    path = work / "generation" / arm / iid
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
    actionable = {e["request"] for e in events if e["event_type"] == "assignment_presented"}
    actions = [
        e
        for e in events
        if e["event_type"] == "action" and actionable.intersection(e.get("requests", []))
    ]
    stats["turns_with_visible_assignment"] = len(actions)
    stats["first_finish_intent"] = next(
        (e["event_id"] for e in actions if e["actor"] == lead and e["status"] == "finish_intent"),
        None,
    )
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
    stats["peer_returns"] = []
    for e in messages:
        if e["target"] != lead or e["finding"] not in seen:
            continue
        seq = seen[e["finding"]]["event_id"]
        stats["peer_returns"].append(
            dict(
                actor=e["actor"],
                fid=e["finding"],
                event=seq,
                reply_to=e.get("reply_to"),
                before_first_finish=seq < (stats["first_finish_intent"] or float("inf")),
                sender_action_number=sum(
                    a["actor"] == e["actor"] and a["event_id"] < e["event_id"] for a in actions
                ),
            )
        )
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
    stats["confirmed_applications"] = application_audit(path, events, seen)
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
        score = work / "scores" / arm / iid / "score.json"
        if score.exists():
            stats["official"] = load(score).get("resolved")
            if type(stats["official"]) is bool:
                stats["correct_delivery"] = bool(stats["official"] and final["finished"])
    score_dir = work / "scores" / arm / iid
    reports = list(score_dir.rglob("report.json"))
    if len(reports) == 1:
        raw = load(reports[0])[iid]
        stats["infra_failure"] = raw["infra_failure"]
        stats["checks"] = {
            k: dict(passed=len(v["success"]), failed=v["failure"])
            for k, v in raw["tests_status"].items()
            if k in ("FAIL_TO_PASS", "PASS_TO_PASS")
        }
    return stats


if __name__ == "__main__":
    print(json.dumps({a: report(a) for a in ("KEEP", "ADAPT")}, indent=2))
