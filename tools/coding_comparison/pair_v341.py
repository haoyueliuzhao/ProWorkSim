"""Single frozen action versus normal parallel dispatch. No further policy calls."""

from pathlib import Path
import sys
import json
import os
import hashlib

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from native_v341 import (
    configure,
    ART,
    read,
    write,
    digest,
    pilot,
    PLAN,
    point,
    SAVE,
    NEW,
    old,
    Local,
)
from proworksim_coding.coordination_window import Window
from proworksim_coding.continuation import resume
from proworksim_coding.windows import wire

PROTOCOL = ART / "paired-protocol.json"


def boundary(k):
    t, left = point(k)
    task, home, events = old.history(k)
    mail = [
        old.attachment(home, e)
        for e in events
        if e["kind"] == "share" and not t.messages[e["id"]]["seen"] and e["recipient"] in t.package
    ]
    states = {
        m: read((SAVE if k in NEW else old.SAVE) / k / (m + ".json"))["state"] for m in t.package
    }
    for m, s in states.items():
        assert s["candidate"]["tree"] == t.current[m] and s["member"] == m
    # Launcher metadata is derived from the pinned panel at presentation time.
    # It was not part of the archived state. Bind the current code separately.
    task = {k: v for k, v in task.items() if k != "public_tests"}
    identity = hashlib.sha256(
        json.dumps([task, events, states, mail, left], sort_keys=True).encode()
    ).hexdigest()
    return t, left, states, mail, identity


def freeze():
    if PROTOCOL.exists():
        raise FileExistsError(PROTOCOL)
    plan = read(PLAN)
    sdk = read(ART / "sdk-control.json")
    assert sdk["phase"] == "ACTIVE" and not sdk["verified"]
    audit = read(ART / "decision-audit.json")
    if not audit["candidates"]:
        raise ValueError("No qualified T2 intervention")
    picked = audit["candidates"][0]
    k = picked["key"]
    t, left, states, mail, identity = boundary(k)
    assert read(SAVE / k / "T2.json") == json.loads(json.dumps(wire(t, left, "T2")))
    (r,) = [r for r in audit["records"] if r["key"] == k and r["condition"] == "T2"]
    assert r["votes"]["accept"] == 2 and r["decision"]["operation"] == picked["operation"]
    charge = r["usage"]["total_tokens"]
    Window().start(t, picked["operation"], left - charge)
    iid = t.task["instance_id"]
    inputs = [
        HERE,
        PLAN,
        HERE.with_name("native_v341.py"),
        HERE.with_name("review_v341.py"),
        ART / "sdk-control.json",
        ART / "decision-audit.json",
        HERE.with_name("prepare_v335.py"),
        HERE.with_name("score_verified25.py"),
        HERE.with_name("score_transport_local_v318.py"),
        *(ROOT / "src/proworksim_coding").glob("*.py"),
    ]
    write(
        PROTOCOL,
        dict(
            point=k,
            operation=picked["operation"],
            intervention=r["decision"]["action"],
            order=r["order"],
            identity=identity,
            model=plan["model"],
            revision=plan["revision"],
            seed=plan["seed"],
            jobs=[[iid, a] for a in ["KEEP", "ADAPT"]],
            prefix_tokens=5000000 - left,
            decision_charged_once=charge,
            remaining_each=left - charge,
            base_tools="identical native SDK, same timing status, no further reassessment",
            goal="exploratory additional opportunity, receipt, return, adoption, version check and official outcome; single pair only",
            files={**plan["files"], **{str(p.relative_to(ROOT)): digest(p) for p in inputs}},
        ),
    )


def generate(plan, iid, arm, slot):
    t, left, states, mail, identity = boundary(plan["point"])
    assert t.task["instance_id"] == iid and identity == plan["identity"]
    folder = pilot.WORK / "generation" / arm / iid
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        plan["remaining_each"],
        plan["model"],
        plan["seed"],
    )
    if plan.get("recovery"):
        from recover_v342 import Continuation

        model = Continuation(model, plan, arm, iid)
    if plan.get("conditions"):
        from proworksim_coding.validation_window import ValidationWindow

        t.task["verification"] = True
        ctrl = ValidationWindow(**plan["conditions"][arm])
    else:
        ctrl = Window()
    result = resume(
        t,
        states,
        mail,
        model,
        folder,
        plan["operation"] if arm == "ADAPT" else None,
        coordinator=ctrl,
    )
    write(
        folder / "terminal.json",
        dict(result, checkpoint=identity, phase=ctrl.state, accounted=5000000 - model.remaining),
    )


def dispatch(entry, profile, protocol, prepare):
    os.umask(0o077)
    if not os.getuid():
        raise RuntimeError("ordinary user only")
    configure(profile, entry)
    op, *args = sys.argv[1:]
    if op == "freeze":
        prepare()
        return
    plan = read(protocol)
    for p, h in plan["files"].items():
        if digest(ROOT / p) != h:
            raise ValueError(p)
    if op == "launch":
        pilot.launch()
    elif op == "queue":
        devices = pilot.cards
        pilot.cards = lambda: [c for c in devices() if c not in plan.get("exclude", [])][
            : min(len(plan["jobs"]), 4 if plan.get("conditions") else 2)
        ]
        checked = pilot.resources.concurrency
        limit = 2 if plan.get("conditions") and len(devices()) < 4 else 1
        pilot.resources.concurrency = lambda sizes: [min(n, limit) for n in checked(sizes)]
        pilot.queue(plan)
    elif op == "serve":
        import serve_local_v318

        serve_local_v318.main("Q", args[0], profile, args[1], "shared", kv_bytes=13 * 1024**3)
    elif op in ("generate", "score") and args[:2] in plan["jobs"]:
        iid, arm, slot = args
        if op == "generate":
            generate(plan, iid, arm, slot)
        else:
            from prepare_v335 import install_scorer

            install_scorer().score(iid, arm, pilot.LABEL, pilot.LABEL, frozen_panel=old.PANEL)
    else:
        raise ValueError(op)


if __name__ == "__main__":
    dispatch(HERE, "v341p", PROTOCOL, freeze)
