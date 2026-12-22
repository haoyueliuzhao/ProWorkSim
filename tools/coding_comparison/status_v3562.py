"""Read live v356.2 receipts; never count a launch or an SDK close as a score."""

from collections import Counter
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/local-v356r2"


def read(p):
    try:
        return json.loads(p.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def status():
    plan = read(ROOT / "artifacts/local-v356r2/protocol.json")
    log = RUN / "progress.jsonl"
    rows = (
        [json.loads(s) for s in log.read_text().splitlines() if s.endswith("}")]
        if log.exists()
        else []
    )
    cards = {}
    slots = {}
    active = set()
    issues = []
    for e in rows:
        k = (e.get("task"), e.get("arm"))
        if e["event"] == "loading":
            cards[e["slot"]] = e["card"]
        if e["event"] == "ready":
            slots[e["slot"]] = e["capacity"]
        if e["event"] == "released":
            cards.pop(e["slot"], None)
            slots.pop(e["slot"], None)
        if e["event"] == "generate":
            active.add(k)
        if e["event"] == "generate_end":
            active.discard(k)
        if e.get("rc") or e["event"] in ("replica_unavailable", "cache_unavailable", "exception"):
            issues.append([*k, e["event"], e.get("rc")])
    groups = {g: Counter() for g in ("A0", "A1", "A2", "A3")}
    sizes = {g: Counter() for g in groups}
    blocks = Counter()
    for iid, key in plan["jobs"]:
        d = RUN / "generation" / key / iid
        g = plan["arms"][key]["group"]
        t = read(d / "terminal.json")
        s = read(RUN / "scores" / key / iid / "score.json")
        known = type(s.get("resolved")) is bool
        if known:
            blocks[iid, plan["arms"][key]["seed"]] += 1
        if s and not known:
            issues.append([iid, key, "unknown", s.get("reason")])
        groups[g].update(
            planned=1,
            running=(iid, key) in active,
            called=next(d.glob("calls/*/*/response.json"), None) is not None,
            generated=bool(t),
            scored=known,
            code=s.get("resolved") is True,
            delivered=t.get("finished") is True and s.get("resolved") is True,
        )
        events = read(d / "timeline.json") or []
        first = next((e for e in events if e["event_type"] == "opening"), None)
        if first:
            sizes[g][len(first["graph"]["team"])] += 1
            if first["status"] == "fixed" and g in ("A2", "A3"):
                sizes[g]["fallback"] += 1
    return dict(
        cards=cards,
        capacity=sum(slots.values()),
        groups=groups,
        team_sizes=sizes,
        complete_blocks=sum(n == 4 for n in blocks.values()),
        issues=issues,
    )


if __name__ == "__main__":
    print(json.dumps(status(), indent=2))
