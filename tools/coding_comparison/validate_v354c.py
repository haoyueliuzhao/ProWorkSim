"""Roster order counterfactual and one archived collision. No Worker or grade."""

# ruff: noqa: E402
import os
import sys
import json
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
import validate_v354 as q
from validate_v354 import pilot, base, read, write, Local, Timeline, initialize, digest, public
from proworksim_coding.decision_contract import Resolve, VERSION
from proworksim_coding.flow_runtime import restore

PROFILE = "v354c"
ART = ROOT / "artifacts/local-v354c"
PLAN = ART / "protocol.json"
PRE = ROOT / "runs/local-v354a/generation/prefix/sympy__sympy-21847"


def collision():
    files = [
        p
        for p in (PRE / "G11/calls/OSA").glob("*/request.json")
        if "correction" not in json.loads(read(p)["messages"][1]["content"])
    ]
    (p,) = files
    r = read(p.with_name("response.json"))
    t, *_ = restore(read(PRE / "start/boundary.json"))
    events = read(PRE / "events.json")
    e = next(x for x in events if x.get("request") == r["id"] and x["event_type"] == "assessment")
    t.events = events[: e["event_id"]]
    t.clock = e["event_time"]
    t.task["factor"] = "G11"
    state = json.loads(read(p)["messages"][1]["content"])
    assert (
        t.plan == state["organization"]
        and t.graph_version == state["version"]
        and e["status"] == "invalid"
    )
    funcs = [c["function"] for c in r["choices"][0]["message"]["tool_calls"]]
    assert {f["name"] for f in funcs} == {"KEEP", "SET_SCHEDULE"}
    state["remaining"] -= e["tokens"]
    return t, Resolve(t, funcs, r["id"]), state


def freeze():
    old = read(ROOT / "artifacts/local-v354b/protocol.json")
    ids = [iid for iid, k in old["jobs"] if k == "opening"]
    assert len(ids) == 12 and not PLAN.exists()
    collision()
    ART.mkdir(exist_ok=True)
    files = [ROOT / p for p in old["files"] if not p.endswith("validate_v354b.py")] + [
        HERE,
        *sorted((ROOT / "src/proworksim_coding").glob("*.py")),
        PRE / "events.json",
        PRE / "start/boundary.json",
        *sorted((PRE / "G11/calls/OSA").glob("*/*.json")),
    ]
    orders = {iid: ("BCDA", "CDAB", "DABC")[i % 3] for i, iid in enumerate(ids)}
    write(
        PLAN,
        dict(
            version=VERSION,
            model=old["model"],
            revision=old["revision"],
            seed=old["seed"],
            team_tokens=old["team_tokens"],
            orders=orders,
            thinking=True,
            context=131072,
            osa_output=6144,
            jobs=[["prior-conflict", "resolution"]] + [[iid, "opening"] for iid in ids],
            files={str(p.relative_to(ROOT)): digest(p) for p in files},
            design="Same public issues and seed as v354b. Rotate eligible enum only, no added instructions. Compare actual owner and team size. Resolve a previously observed conflicting pair once, keep arguments unchanged or withdraw; no continuation or grade.",
        ),
    )


def trial(iid, key, slot, plan):
    dest = pilot.WORK / "generation" / key / iid
    dest.mkdir(parents=True, exist_ok=False)
    m = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        dest / "start",
        plan["team_tokens"],
        plan["model"],
        plan["seed"],
    )
    m.audit_contract = True
    if key == "resolution":
        t, conflict, state = collision()
        req = conflict.wire(state)
        m.budget = state["remaining"]
        ans = m("OSA", req)
        try:
            d = conflict.resolve(t, ans)
            report = dict(
                status="retained" if d else "withdrawn",
                original=conflict.request,
                request=ans["id"],
                choice=d and d["action"],
                order=d and d["order"],
                focus=d and d["focus_events"],
            )
        except (ValueError, TypeError, KeyError) as exc:
            report = dict(status="invalid", error=str(exc))
        write(dest / "result.json", dict(report, tokens=m.used))
    else:
        t = Timeline(
            dict(
                public(iid),
                contract_v354=True,
                flow=True,
                verification=True,
                unified=True,
                arm="O",
                opening_id_order=plan["orders"][iid],
            )
        )
        initialize(t, m, "O")
        calls = q.reviews(t.events)
        assert sum(c["tokens"] for c in calls) == m.used
        out = dict(
            task=iid,
            scope=key,
            opening_calls=calls,
            members=len(t.package),
            opening_tokens=m.used,
            fallback=any(e["event_type"] == "opening_fallback" for e in t.events),
            graph=t.plan,
        )
        write(dest / "result.json", out)


def main(op, *args):
    if not os.getuid():
        raise PermissionError()
    os.umask(0o077)
    q.HERE, q.PROFILE, q.IPC, q.PLAN = HERE, PROFILE, ROOT / "runs/c4", PLAN
    if op == "freeze":
        return freeze()
    if op == "generate":
        base.configure(PROFILE, HERE)
        plan = read(PLAN)
        assert list(args[:2]) in plan["jobs"]
        if not all(digest(ROOT / rel) == h for rel, h in plan["files"].items()):
            raise ValueError("changed inputs")
        return trial(*args, plan)
    return q.main(op, *args)


if __name__ == "__main__":
    main(*sys.argv[1:])
