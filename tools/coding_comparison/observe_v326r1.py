"""Read v326.1 trial outputs only. No model calls and no writes to generated candidates."""

from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from peer_trial_v326 import WORK, VERSION

ROOT = Path(__file__).resolve().parents[2]
GEN = WORK / "generation"
ART = ROOT / "artifacts" / ("local-" + VERSION)
OLD = ROOT / "artifacts/local-v326/independence.json"


def read(path, default=None):
    try:
        return json.loads(path.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def exercise(folder, arm, old):
    rec = read(folder / "generation-status.json", {})
    end = read(folder / "endpoints.json", {})
    calls = read(folder / "local-calls.json", [])
    workers = [c for c in calls if c["role"] == "worker"]
    row = dict(
        task=folder.name,
        arm=arm,
        status=rec.get("status", "running" if (folder / "started.json").exists() else "pending"),
        calls=len(calls),
        worker_calls=len(workers),
        tokens=sum(c["total_tokens"] for c in calls),
        thinking_calls=sum(c.get("thinking") is True for c in calls),
        reasoning_observed=sum(
            bool(c.get("reasoning_tokens") or c.get("reasoning_present")) for c in calls
        ),
        code=end.get("code", {}).get("resolved"),
        delivery=end.get("delivery", {}).get("resolved"),
        old_code=old["code"],
        old_delivery=old["delivery"],
        old_tokens=old["tokens"],
    )
    ep = folder / "episode"
    if workers:
        wire = read(ep / "api" / workers[0]["request"] / "http_request.raw")
        current = json.loads(wire["messages"][-1]["content"])
        row["condition_ok"] = (
            ("independent_work" in current["decision_context"]) == (arm in "BD")
            and ("independent_evidence" in current["task_context"]) == (arm in "CD")
            and "Resolve recorded conflict markers" in wire["messages"][0]["content"]
            and wire["chat_template_kwargs"]["enable_thinking"] is True
            and read(folder / "opening.json")["status"] == "fixed"
        )
    if rec.get("status") != "closed":
        return row
    if rec.get("logical_tokens") != row["tokens"] or row["tokens"] > 5_000_000:
        raise ValueError("usage")
    if read(ep / "result.json")["decisions"]:
        raise ValueError("organization changed")
    events = read(ep / "boundary.json")["outcomes"]
    actions = Counter()
    for step in events:
        response = step.get("response") or {}
        result = response.get("result") or {}
        action = (step.get("decision") or {}).get("action")
        if response.get("ok"):
            if action == "integrate_patch":
                actions["merges"] += 1
                actions["text_conflicts"] += int(bool(result.get("conflict_count")))
            if action == "send_message" and result.get("message_sequence") is not None:
                actions["messages_from_" + step["worker_id"]] += 1
            if action == "work_note":
                key = step["decision"]["arguments"].get("key")
                if key in {"peer_skip", "peer_use", "peer_challenge"}:
                    actions[key] += 1
        else:
            code = ((response.get("error") or {}).get("rejection") or {}).get("code")
            if code in {
                "structural_merge_conflict",
                "superseded_patch",
                "unresolved_integration_conflict",
            }:
                actions[code] += 1
    early = set()
    for line in (ep / "runtime/experience.jsonl").open():
        event = json.loads(line)
        if event["kind"] == "peer_sequence_v326_1":
            if event["payload"].get("first_note", {}).get("prior_to_exchange"):
                early.add(event["worker_id"])
    row.update(
        actions=dict(actions),
        both_early_notes=len(early) == 2,
        conflict=bool(actions["text_conflicts"] or actions["structural_merge_conflict"]),
        old_conflict=any("conflict" in m["state"] for m in old["merges"]),
    )
    if end:
        row["marker_in_patch"] = "+<<<<<<< working-copy" in (folder / "locked.patch").read_text(
            errors="replace"
        )
    return row


def snapshot():
    baseline = read(OLD)["teams"]
    items = []
    for old in baseline:
        arm = old["arm"]
        folder = GEN / ("Q-" + arm) / old["task"]
        try:
            items.append(exercise(folder, arm, old))
        except (ValueError, KeyError, IndexError, AttributeError, TypeError, OSError) as exc:
            items.append(
                dict(task=folder.name, arm=arm, status="audit_error", error=type(exc).__name__)
            )
    groups = {}
    for arm in "ABCD":
        rows = [r for r in items if r["arm"] == arm]
        closed = [r for r in rows if r["status"] == "closed"]
        known = [r for r in closed if type(r["code"]) is type(r["delivery"]) is bool]
        groups[arm] = dict(
            status=dict(Counter(r["status"] for r in rows)),
            live_calls=sum(r.get("calls", 0) for r in rows),
            condition_verified=sum(r.get("condition_ok", False) for r in rows),
            graded=len(known),
            correct=sum(r["code"] for r in known),
            delivery=sum(r["delivery"] for r in known),
            gained=[r["task"] for r in known if r["delivery"] and not r["old_delivery"]],
            lost=[r["task"] for r in known if not r["delivery"] and r["old_delivery"]],
            mean_closed_tokens=round(sum(r["tokens"] for r in closed) / len(closed))
            if closed
            else None,
            teams_with_conflicts=sum(r["conflict"] for r in closed),
            paired_prior_conflicts=sum(r["old_conflict"] for r in closed),
            both_early_notes=sum(r["both_early_notes"] for r in closed),
            marker_candidates=sum(r.get("marker_in_patch", False) for r in known),
        )
    return dict(observed=datetime.now().astimezone().isoformat(), groups=groups, rows=items)


if __name__ == "__main__":
    if sys.argv[1:] == ["--on-completion"]:
        while not read(GEN / "summary.json"):
            time.sleep(60)
    report = snapshot()
    if sys.argv[1:] == ["--on-completion"]:
        tmp = WORK / "comparison.tmp"
        tmp.write_text(json.dumps(report, indent=2) + "\n")
        tmp.replace(WORK / "comparison.json")
    print(json.dumps(report["groups"], indent=2))
