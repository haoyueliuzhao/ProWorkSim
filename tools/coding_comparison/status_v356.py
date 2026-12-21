"""Lightweight monitoring. A service process or a dispatched slot is not a model result."""

from collections import Counter
from pathlib import Path
import json
from measure_v356 import outcomes

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "runs/local-v356"


def read(p):
    try:
        return json.loads(p.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def status():
    plan = read(ROOT / "artifacts/local-v356/protocol.json")
    events = [
        json.loads(line)
        for line in (WORK / "progress.jsonl").read_text().splitlines()
        if line.endswith("}")
    ]
    jobs = {(e["task"], e["arm"]) for e in events if e["event"] == "generate"}
    busy = {e["slot"]: e["card"] for e in events if e["event"] == "loading"}
    for event in events:
        if event["event"] == "released":
            busy.pop(event["slot"], None)
    groups = {k: Counter() for k in ("S0", "M0", "P2")}
    problems = [
        e
        for e in events
        if e.get("rc") or e["event"] in ("exception", "cache_unavailable", "replica_unavailable")
    ]
    for task, key in plan["jobs"]:
        info = plan["arms"][key]
        group = info["group"]
        d = WORK / "generation" / key / task
        paths = [d] if group != "P2" else [d / f"search-{j}" for j in (0, 1)]
        if group == "M0":
            paths.append(WORK / "opening" / str(info["seed"]) / task)
        called = any(next(p.glob("calls/*/*/request.json"), None) for p in paths)
        t = read(d / "terminal.json")
        g = read(WORK / "scores" / key / task / "score.json")
        y = outcomes(t, g)
        if g and y["code"] is None:
            problems.append(dict(arm=key, task=task, reason=g.get("reason")))
        groups[group].update(
            planned=1,
            dispatched=(task, key) in jobs,
            called=called,
            generation_done=bool(t),
            scored=y["code"] is not None,
            code=y["code"] is True,
            finished=y["delivery"] is True,
            success=y["success"] is True,
        )
    return dict(
        cards=list(busy.values()),
        events=Counter(e["event"] for e in events),
        groups=groups,
        problems=problems,
    )


if __name__ == "__main__":
    print(json.dumps(status(), indent=2))
