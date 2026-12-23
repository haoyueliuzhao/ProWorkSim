"""Read-only live S/F/D status, with scoring and organization execution kept separate."""

from collections import Counter
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    try:
        return json.loads(path.read_bytes())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def status(root):
    plan = read(ROOT / "artifacts/local-v357/protocol.json")
    log = (root / "progress.jsonl").read_text().splitlines()
    slots = {}
    active = {}
    errors = []
    interrupted = set()
    started = set()
    for line in log:
        if not line.endswith("}"):
            continue
        e = json.loads(line)
        kind = e["event"]
        if kind == "loading":
            slots[e["slot"]] = dict(card=e["card"], capacity=0)
        if kind == "ready":
            slots[e["slot"]]["capacity"] = e["capacity"]
        if kind in ("replica_unavailable", "released"):
            slots.pop(e["slot"], None)
        key = (e.get("task"), e.get("arm"))
        if kind == "generate":
            active[key] = e["slot"]
            started.add(key)
        if kind == "direct_stop":
            interrupted.update(active)
            active.clear()
        if kind == "generate_end":
            active.pop(key, None)
        if e.get("rc") or kind in ("replica_unavailable", "cache_unavailable", "exception"):
            errors.append([*key, kind, e.get("rc")])
    groups = {k: Counter() for k in "SFD"}
    trials = {}
    policy = Counter()
    for iid, k in plan["jobs"]:
        folder = root / "generation" / k / iid
        terminal = read(folder / "terminal.json")
        score = read(root / "scores" / k / iid / "score.json")
        known = type(score.get("resolved")) is bool
        usage = Counter()
        for path in folder.glob("calls/*/*/response.json"):
            result = read(path).get("usage", {})
            if result:
                usage.update(
                    requests=1,
                    tokens=result["total_tokens"],
                    inputs=result["prompt_tokens"],
                    outputs=result["completion_tokens"],
                )
        groups[k].update(usage)
        groups[k].update(
            planned=1,
            stopped=(iid, k) in interrupted and not terminal,
            not_started=(iid, k) not in started,
            active=(iid, k) in active,
            called=bool(usage),
            terminal=bool(terminal),
            scored=known,
            code=score.get("resolved") is True,
            correct_delivery=score.get("resolved") is True and terminal.get("finished") is True,
        )
        if score and not known:
            errors.append([iid, k, "unscored", score.get("reason")])
        if known and terminal:
            trials.setdefault(iid, {})[k] = int(score["resolved"] and terminal["finished"])
        if k == "D":
            for event in read(folder / "timeline.json") or []:
                if event["event_type"] == "organization_result":
                    name = event["operation"] if event["status"] == "activated" else event["status"]
                    policy[name] += 1
                elif event["event_type"] == "artifact_review":
                    policy["peer_reviews"] += 1
                    policy["counted_reviews"] += bool(
                        event["status"] in ("passed", "failed") and event["result"].get("tests")
                    )
    paired = {}
    for other in "SF":
        values = [r["D"] - r[other] for r in trials.values() if other in r and "D" in r]
        paired["D-" + other] = dict(
            n=len(values), wins=values.count(1), ties=values.count(0), losses=values.count(-1)
        )
    return dict(
        slots=slots,
        groups=groups,
        complete_triples=sum(len(r) == 3 for r in trials.values()),
        paired=paired,
        organization=policy,
        errors=errors,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            status(
                Path(sys.argv[1])
                if len(sys.argv) > 1
                else ROOT.parent / "ProWorkSim/runs/local-v357r1"
            ),
            indent=2,
        )
    )
