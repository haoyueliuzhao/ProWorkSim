"""Read-only online check of v369 requests and results. Skip incomplete writes."""

import json
from collections import Counter, defaultdict
from pathlib import Path
import sys


def read(p):
    try:
        return json.loads(p.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def lines(p):
    if not p.exists():
        return []
    with p.open() as f:
        return [json.loads(line) for line in f if line.endswith("\n")]


def inspect(root, label, task):
    group, seed = label.split("-")
    folder = root / "generation" / label / task
    events = read(folder / "timeline.json") or lines(folder / "events.jsonl")
    score = read(root / "scores" / label / task / "score.json").get("resolved")
    term = read(folder / "terminal.json")
    c = Counter(
        started=1,
        ended=int(bool(term)),
        scored=int(type(score) is bool),
        code=int(score is True),
        correct=int(score is True and bool(term.get("finished"))),
        interrupted=int((folder / "interruption.json").exists()),
    )
    reports = {}
    handoffs = set()
    for ev in events:
        tag = ev["event_type"]
        if tag == "report_published" and ev["target"] == "A":
            reports.setdefault((ev["actor"], ev["work_package"]), ev["event_id"])
        elif tag == "assignment_result" and ev.get("handoff"):
            handoffs.add(ev["event_id"])
        elif (
            tag == "send"
            and ev["target"] == "A"
            and ev.get("mode") in ("explicit", "automatic_finish")
        ):
            c["reports"] += 1
            rows = ev.get("provenance", {}).get("observed_checks", [])
            c["with_receipts"] += int(bool(rows))
            for row in rows:
                n = row["event"]
                if not 0 < n < ev["event_id"]:
                    c["wrong_receipt"] += 1
                    continue
                origin = events[n - 1]
                result = origin.get("result", origin)
                if (
                    origin["actor"],
                    origin["work_package"],
                    origin["project_version"],
                    result.get("invocation"),
                ) != (ev["actor"], ev["work_package"], row["tree"], row["input_id"]):
                    c["wrong_receipt"] += 1
    shown = set()
    owner_cursor = 0
    for f in folder.glob("calls/*/*/response.json"):
        response = read(f)
        if not response:
            continue
        c["tokens"] += response["usage"]["total_tokens"]
        c["responses"] += 1
        audit = read(f.with_name("prompt.json"))
        req = read(f.with_name("request.json"))
        if req.get("seed") != int(seed) or not audit.get("run_id", "").startswith(
            root.name.removeprefix("local-") + "/"
        ):
            c["config_mismatch"] += 1
        if not req.get("tools") or audit.get("agent_id") == "OSA":
            continue
        member = audit["agent_id"]
        through = audit["graph_snapshot"]["through"]
        payload = req["messages"][-1]["content"].split("\n", 3)
        state = json.loads(payload[2])
        if group == "D2":
            c["focused_requests"] += 1
            c["goal_mismatch"] += int(
                payload[3].count("Current objective:") != 1
                or state.get("primary_goal") != audit["phase"]
            )
        if member != "A":
            key = member, state["work_package"]
            if reports.get(key, through + 1) <= through:
                c["after_report"] += 1
                c["stale_reminders"] += int(bool(state.get("report_due")))
        else:
            owner_cursor = max(owner_cursor, through)
            seen = {h["event"] for h in state.get("handoffs", [])}
            shown.update(seen)
            if group == "D2" and state.get("primary_goal") == "repair":
                c["repair"] += 1
                risks = state["evidence_board"]["open_failures"]
                c["unsubstantiated_repair"] += int(
                    not any(
                        x["applicability"] in ("same_snapshot", "auxiliary_only") for x in risks
                    )
                )
    c["responding"] = int(c["responses"] > 0)
    c["handoffs"] = len(handoffs)
    c["handoffs_shown"] = len(shown & handoffs)
    c["handoffs_without_owner_turn"] = sum(i > owner_cursor for i in handoffs)
    c["missing_handoffs"] = sum(i <= owner_cursor and i not in shown for i in handoffs)
    if term:
        c["usage_mismatch"] = int(c["tokens"] != term["tokens"])
    return c


def observe(root):
    log = lines(root / "progress.jsonl")
    by = defaultdict(Counter)
    details = []
    for e in log:
        if e["event"] != "generate":
            continue
        label = e["arm"]
        row = inspect(root, label, e["task"])
        by[label.split("-")[0]].update(row)
        details.append(dict(task=e["task"], arm=label, counts=row))
    totals = Counter()
    for counts in by.values():
        totals.update(counts)
    return dict(
        queue=Counter(e["event"] for e in log),
        errors=[e for e in log if e.get("rc") or e["event"] == "exception"],
        totals=totals,
        groups=by,
        rows=details,
    )


if __name__ == "__main__":
    result = observe(Path(sys.argv[1]))
    if "--detail" not in sys.argv:
        del result["rows"]
    print(json.dumps(result, indent=2))
