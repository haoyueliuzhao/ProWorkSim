"""Separate exploratory pair only. The prespecified four-point v340-C panel stays closed."""

from pathlib import Path
from hashlib import sha256
import json
import os
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from native_v340 import pilot, configure, ART, SAVE, PANEL, read, write, digest, PLAN
from checkpoint_v340 import history, project
from proworksim_coding.continuation import resume
from proworksim_coding.model import Local

KEY = "B7"
PROTOCOL = ART / "single-exploratory-pair.json"


def boundary():
    task, _, events = history(KEY)
    encoded = json.dumps(events, sort_keys=True).encode()
    return task, events, sha256(encoded).hexdigest()


def freeze():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    prior = read(PLAN)
    results = read(ART / "decision-audit.json")
    assert results["screen"] == [KEY]
    (r,) = [x for x in results["points"] if x["key"] == KEY and x["condition"] == "T1"]
    assert r["dimensions"] == ["D3"] and r["decision"]["option"] == "connect_A_C"
    assert read(ART / "sdk-control.json")["channel_check"]["actions"] == ["A", "C", "A", "C", "A"]
    task, events, s = boundary()
    t = project(task, events)
    assert all(x["seen"] for x in t.messages.values()) and set(t.package) == set("ABCD")
    assert 5_000_000 - events[-1]["used"] - r["tokens"] > 0
    frozen = read(SAVE / KEY / "T1.json")
    from proworksim_coding.timing_policy import decision_wire

    assert frozen == json.loads(json.dumps(decision_wire(t, 5_000_000 - events[-1]["used"], "T1")))
    for p, checksum in prior["files"].items():
        if digest(ROOT / p) != checksum:
            raise ValueError(p)
    files = [
        HERE,
        HERE.with_name("native_v340.py"),
        HERE.with_name("prepare_v335.py"),
        HERE.with_name("score_verified25.py"),
        HERE.with_name("score_transport_local_v318.py"),
        ROOT / "src/proworksim_coding/continuation.py",
        ART / "sdk-control.json",
        ART / "decision-audit.json",
        PLAN,
    ]
    write(
        PROTOCOL,
        dict(
            scope="single exploratory mechanism pair only, outside 4-point panel",
            point=KEY,
            jobs=[[task["instance_id"], arm] for arm in ("KEEP", "ADAPT")],
            prefix=s,
            seed=318,
            team=5000000,
            option=r["decision"]["option"],
            schedule=r["order"],
            prior_tokens=events[-1]["used"],
            reserved_decision_both=r["tokens"],
            remaining_each=5000000 - events[-1]["used"] - r["tokens"],
            single_intervention=True,
            further_channel_requests=False,
            model=prior["model"],
            revision=prior["revision"],
            files={**prior["files"], **{str(p.relative_to(ROOT)): digest(p) for p in files}},
        ),
    )


def generate(plan, iid, arm, slot):
    task, events, identity = boundary()
    assert plan["prefix"] == identity and task["instance_id"] == iid
    t = project(task, events)
    states = {m: read(SAVE / KEY / (m + ".json"))["state"] for m in t.package}
    folder = pilot.WORK / "generation" / arm / iid
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        plan["remaining_each"],
        plan["model"],
        plan["seed"],
    )
    result = resume(t, states, [], model, folder, plan["option"] if arm == "ADAPT" else None)
    write(
        folder / "terminal.json",
        dict(result, prefix=identity, accounted=plan["team"] - model.remaining),
    )


if __name__ == "__main__":
    os.umask(0o077)
    if not os.getuid():
        raise RuntimeError("ordinary user only")
    configure("v340c", HERE)
    op, *args = sys.argv[1:]
    if op == "freeze":
        freeze()
        sys.exit()
    plan = read(PROTOCOL)
    for p, h in plan["files"].items():
        if digest(ROOT / p) != h:
            raise ValueError(p)
    if op == "launch":
        pilot.launch()
    elif op == "queue":
        devices = pilot.cards
        pilot.cards = lambda: devices()[:2]
        checked = pilot.resources.concurrency
        pilot.resources.concurrency = lambda sizes: [min(n, 1) for n in checked(sizes)]
        pilot.queue(plan)
    elif op == "serve":
        import serve_local_v318

        serve_local_v318.main("Q", args[0], "v340c", args[1], "shared", kv_bytes=13 * 1024**3)
    elif op in ("generate", "score") and args[:2] in plan["jobs"]:
        iid, arm, slot = args
        if op == "generate":
            generate(plan, iid, arm, slot)
        else:
            from prepare_v335 import install_scorer

            install_scorer().score(iid, arm, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    else:
        raise ValueError(op)
