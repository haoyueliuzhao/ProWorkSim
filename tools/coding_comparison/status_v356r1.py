"""Monitor both queues by original task and seed. Failed original attempts stay visible."""

from collections import Counter
import json
from status_v356 import ROOT, WORK, read
from measure_v356 import outcomes

REV = ROOT / "runs/local-v356r1"


def events(p):
    if not p.is_file():
        return []
    return [json.loads(s) for s in p.read_text().splitlines() if s.endswith("}")]


def status():
    plan = read(ROOT / "artifacts/local-v356/protocol.json")
    dispatched = read(REV / "dispatch.json")
    revised = {tuple(key) for key in dispatched.get("jobs", [])}
    retry = {(x["task"], x["arm"]) for x in dispatched.get("retries", [])}
    ready = 0
    slots = Counter()
    active = set()
    failed = []
    running = {}
    for d in (WORK, REV):
        for e in events(d / "progress.jsonl"):
            event = e["event"]
            slot = (d.name, e.get("slot"))
            if event == "loading":
                running[slot] = e["card"]
            elif event == "released":
                running.pop(slot, None)
                slots.pop(slot, None)
            elif event == "ready":
                slots[slot] = e["capacity"]
            elif event == "generate":
                active.add((d.name, e["task"], e["arm"]))
            elif event == "generate_end":
                active.discard((d.name, e["task"], e["arm"]))
            if e.get("rc") or event in ("replica_unavailable", "exception", "cache_unavailable"):
                failed.append(dict(queue=d.name, event=event, task=e.get("task"), arm=e.get("arm")))
    ready = sum(slots.values())
    groups = {k: Counter() for k in ("S0", "M0", "P2")}
    recovery = Counter(planned=len(retry))
    for task, arm in plan["jobs"]:
        k = (task, arm)
        d = REV if k in revised else WORK
        term = read(d / "generation" / arm / task / "terminal.json")
        grade = read(d / "scores" / arm / task / "score.json")
        result = outcomes(term, grade)
        count = dict(
            generating=(d.name, task, arm) in active,
            generated=bool(term),
            scored=result["code"] is not None,
            code=result["code"] is True,
            submitted=result["delivery"] is True,
            correct=result["success"] is True,
            unknown_score=bool(grade and result["code"] is None),
        )
        groups[plan["arms"][arm]["group"]].update(planned=1, **count)
        if k in retry:
            recovery.update(**count)
    return dict(
        cards=list(running.values()),
        capacity=ready,
        dispatch_frozen=bool(dispatched),
        groups=groups,
        recovery=recovery,
        attempt_errors=failed,
    )


if __name__ == "__main__":
    print(json.dumps(status(), indent=2))
