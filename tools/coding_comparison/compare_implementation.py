"""Observe v366 and v367 side by side. No runner imports, feedback or grading changes."""

from collections import Counter
import argparse
import json
from pathlib import Path
import statistics


def read(path):
    return json.loads(path.read_bytes()) if path.exists() else {}


def summarize(root, task, arm):
    path = root / "generation" / arm / task
    term = read(path / "terminal.json")
    score = read(root / "scores" / arm / task / "score.json")
    if not term:
        return {"task": task, "arm": arm, "status": "not_terminal"}
    events = read(path / "timeline.json")
    row = dict(
        task=task,
        arm=arm,
        status=term["delivery_status"],
        declined=bool(term.get("declined")),
        tokens=term["tokens"],
        code=score.get("resolved"),
        correct_delivery=score.get("resolved") and term["finished"],
    )
    spent = 0
    ops = Counter()
    phases = Counter()
    owner_actions = 0
    rows = {}
    for trace in (path / "calls/A").glob("*/prompt.json"):
        meta = read(trace)
        snap = read(trace.with_name("snapshot.json"))
        if not snap:
            continue
        rows[snap["request"]] = meta["phase"]
        phases[meta["phase"]] += 1
    first_source = None
    first_implement = None
    decisions = Counter()
    alert_ids = []
    for e in events:
        kind = e["event_type"]
        if kind in ("action", "partner_decision"):
            spent += e["tokens"]
        if kind == "action" and e["actor"] == "A":
            owner_actions += 1
            if first_implement is None and any(
                rows.get(x) == "implement" for x in e.get("requests", [])
            ):
                first_implement = e["event_id"]
        if (
            kind == "artifact_checkpoint"
            and e["actor"] == "A"
            and e["status"] == "created"
            and first_source is None
        ):
            files = [f for f in e.get("paths", []) if f.startswith("django/") and f.endswith(".py")]
            if files:
                first_source = dict(
                    event=e["event_id"], files=files, owner_actions=owner_actions, team_tokens=spent
                )
        if kind == "organization_result":
            decisions[e["status"]] += 1
            if e["status"] == "activated":
                ops[e["operation"]] += 1
        if kind == "decision_window" and any(
            i["kind"] == "no_new_product" and i["member"] == "A" for i in e["pre_state"]["triggers"]
        ):
            alert_ids.append(e["event_id"])
    row.update(
        first_source=first_source,
        first_implement_phase=first_implement,
        owner_phases=phases,
        owner_alerts=alert_ids,
        owner_actions=owner_actions,
        decisions=decisions,
        actions=ops,
        events_balance=spent == term["tokens"],
    )
    return row


def compare(runs, plan):
    result = {}
    for version in ("v366", "v367"):
        root = runs / ("local-" + version)
        rows = []
        for task, arm in plan["jobs"]:
            original = root / "generation" / arm / task
            override = runs / "local-v367r2"
            use_repair = version == "v367" and (override / "generation" / arm / task).exists()
            if use_repair and (original / "terminal.json").exists():
                raise ValueError("Duplicate normal attempt")
            row = summarize(override if use_repair else root, task, arm)
            row["run"] = "v367r2" if use_repair else version
            prior = read(original / "interruption.json")
            if prior:
                row["interrupted_tokens"] = prior["tokens"]
                row["independent_recovery"] = use_repair
            rows.append(row)
        summary = {}
        for a in plan["arms"]:
            complete = [x for x in rows if x["arm"] == a and x["status"] != "not_terminal"]
            known = [x for x in complete if isinstance(x["code"], bool)]
            times = [x["first_source"]["team_tokens"] for x in complete if x["first_source"]]
            summary[a] = dict(
                completed=len(complete),
                scored=len(known),
                interrupted_tokens=sum(
                    x.get("interrupted_tokens", 0) for x in rows if x["arm"] == a
                ),
                independently_recovered=sum(x.get("independent_recovery", False) for x in complete),
                code=sum(x["code"] for x in known),
                delivered_correct=sum(bool(x["correct_delivery"]) for x in known),
                finished_tokens=sum(x["tokens"] for x in complete),
                no_source=sum(x["first_source"] is None for x in complete),
                median_tokens_to_first_source_if_present=statistics.median(times)
                if times
                else None,
                decisions=sum((Counter(x["decisions"]) for x in complete), Counter()),
            )
        result[version] = dict(summary=summary, rows=rows)
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", type=Path)
    ap.add_argument("output", type=Path)
    a = ap.parse_args()
    result = compare(
        a.runs, read(Path(__file__).resolve().parents[2] / "artifacts/local-v367/protocol.json")
    )
    a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    for k, data in result.items():
        print(k, data["summary"])
