"""Read-only live progress. Distinguish dispatched slots, actual requests and scored results."""

from collections import Counter, defaultdict
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "runs/local-v355"


def read(p):
    try:
        return json.loads(p.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def status():
    plan = read(ROOT / "artifacts/local-v355/protocol.json")
    rows = [
        json.loads(line)
        for line in (WORK / "progress.jsonl").read_text().splitlines()
        if line.endswith("}")
    ]
    groups = {k: Counter() for k in plan["arms"]}
    dispatched = {(x["task"], x["arm"]) for x in rows if x["event"] == "generate"}
    pending = {(x["task"], x["arm"]) for x in rows if x["event"] == "score"}
    failed = [
        x
        for x in rows
        if x.get("rc", 0) or x["event"] in {"exception", "replica_unavailable", "cache_unavailable"}
    ]
    known = defaultdict(set)
    opened = {}
    for iid in plan["tasks"]:
        start = WORK / "opening" / str(plan["seed"]) / iid
        seal = read(start / "sealed.json")
        if seal:
            t = read(start / "boundary.json")["timeline"]
            opened[iid] = dict(
                hash=seal["hash"],
                tokens=seal["tokens"],
                members=len(t["plan"]["team"]),
                fallback=any(x["event_type"] == "opening_fallback" for x in t["events"]),
            )
    for iid, arm in plan["jobs"]:
        p = WORK / "generation" / arm / iid
        term = read(p / "terminal.json")
        m = read(p / "arm.json")
        if m and m["opening"]["hash"] != opened[iid]["hash"]:
            raise ValueError((iid, arm))
        grade = read(WORK / "scores" / arm / iid / "score.json").get("resolved")
        started = next((p / "calls").glob("*/*/request.json"), None) is not None
        if type(grade) is bool:
            known[iid].add(arm)
        groups[arm].update(
            planned=1,
            dispatched=(iid, arm) in dispatched,
            branch_called=started,
            terminal=bool(term),
            score_started=(iid, arm) in pending,
            scored=type(grade) is bool,
            code=grade is True,
            correct=grade is True and term.get("delivery_status") == "DELIVERED",
            accounted_at_branch_end=m.get("logical", 0),
        )
    return dict(
        events=Counter(x["event"] for x in rows),
        issues=[(x.get("task"), x.get("arm"), x["event"], x.get("rc")) for x in failed],
        openings=len(opened),
        fallback=sum(r["fallback"] for r in opened.values()),
        groups=groups,
        complete_blocks=sum(len(v) == 4 for v in known.values()),
    )


if __name__ == "__main__":
    print(json.dumps(status(), indent=2))
