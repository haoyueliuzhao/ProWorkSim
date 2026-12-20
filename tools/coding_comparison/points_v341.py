"""Public prefix projections only. No grader inputs, no future turns."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import os

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
import checkpoint_v340 as old
from proworksim_coding.timing_policy import alternatives, apply

ART = ROOT / "artifacts/local-v341"
SAVE = ROOT / "runs/v341-probes"
NEW = {
    "B9": ("matplotlib__matplotlib-26113", "K", 29, "first presented attachment"),
    "B10": ("sympy__sympy-18763", "K", 26, "analyst sends observation"),
    "B11": ("django__django-11848", "O", 14, "parallel reports from baseline"),
}
KEYS = [*old.POINTS, *NEW, "B12"]


def materialize():
    old.POINTS.update(NEW)
    old.SAVE = SAVE
    with ThreadPoolExecutor(6) as pool:
        jobs = [
            pool.submit(old.replay, k, m) for k in NEW for m in old.active_events(old.history(k)[2])
        ]
        for f in jobs:
            f.result()


def late():
    t, _ = old.load_point("B7")
    path = ROOT / "runs/local-v340c/generation/ADAPT/django__django-11400"
    events = json.loads((path / "timeline.json").read_bytes())[:248]
    assert events[:135] == t.events and events[243]["status"] == "finish_intent"
    left = events[135]["remaining"]
    t.clock = events[135]["observed_time"]
    apply(t, alternatives(t, left)["connect_A_C"])
    t.queue = []
    needed = {i for e in events[138:] for i in e.get("requests", [])}
    responses = {}
    for f in path.glob("calls/*/*/response.json"):
        r = json.loads(f.read_bytes())
        if r["id"] in needed:
            responses[r["id"]] = r
    assert set(responses) == needed
    outgoing = {}
    for e in events[138:]:
        m = e["actor"]
        if e["event_type"] == "action":
            assert t.current[m] == e["project_version"]
            t.cost[m].append(e["tokens"])
            left -= e["tokens"]
            t.last_action[m] = e["event_id"]
            for rid in e["requests"]:
                msg = responses[rid]["choices"][0]["message"]
                for call in msg.get("tool_calls") or []:
                    fn = call["function"]
                    if fn["name"] == "share":
                        outgoing.setdefault(m, []).append(json.loads(fn["arguments"]))
        elif e["event_type"] == "send":
            args = outgoing[m].pop(0)
            assert args.get("recipient", e["target"]) in ("", e["target"])
            f = e["finding"]
            key = e["work_package"]
            reqs = t.work[key]["requirements"]
            ref = args.get("requirement")
            explicit = ref in t.task["requirements"]
            t.messages[f] = dict(
                author=m,
                recipient=e["target"],
                tree=e["project_version"],
                package=key,
                patch=bool(
                    args.get("attach_patch") and e["project_version"] != t.task["base_tree"]
                ),
                sent=e["event_id"],
                seen=None,
                requirements=[ref] if explicit else reqs,
                binding="explicit" if explicit else "assigned_scope_only",
                claim=args["message"][:500],
                evidence_claim=str(args.get("evidence", ""))[:300],
            )
            t.work[key]["reports"].append(f)
        elif e["event_type"] == "attempt_not_sent":
            outgoing[m] = []
        elif e["event_type"] == "presented":
            x = t.messages[e["target"]]
            assert x["recipient"] == m
            x["seen"] = e["event_id"]
            if x["patch"]:
                t.work[x["package"]]["status"] = "delivered"
        else:
            raise ValueError(e["event_type"])
    t.events = events
    t.clock = events[-1]["observed_time"]
    return t, left


def point(k):
    if k == "B12":
        return late()
    if k in NEW:
        old.POINTS.update(NEW)
    return old.load_point(k)


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["replay"]:
        materialize()
    else:
        for k in KEYS:
            t, left = point(k)
            print(
                k,
                left,
                t.package,
                list(alternatives(t, left)),
                [(f, x["seen"], x["patch"]) for f, x in t.messages.items()],
            )
