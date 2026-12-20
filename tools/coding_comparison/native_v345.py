"""Matched fresh continuations. Selection is independent of task scores."""
# ruff: noqa: E402 -- bootstrap the isolated project interpreter.

from collections import defaultdict
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from native_v344 import (
    operate,
    pilot,
    PROTOCOL as PARENT,
    read,
    write,
    digest,
    Local,
    Timeline,
    resume,
    GraphWindow,
)

ART = ROOT / "artifacts/local-v345"
PLAN = ART / "protocol.json"
PRE = ROOT / "runs/local-v344"


def restore(data):
    fields = dict(data["timeline"])
    t = Timeline(fields.pop("task"))
    fields["products"] = {(m, v): x for m, v, x in fields["products"]}
    for key in ("suspended", "closed"):
        fields[key] = set(fields[key])
    for key in ("checks", "cost"):
        fields[key] = defaultdict(list, fields[key])
    vars(t).update(fields)
    states = data["states"]
    for m in t.package:
        if states[m]["candidate"]["tree"] != t.current[m]:
            raise ValueError("checkpoint version mismatch")
    return t, states, [item for items in data["inbox"].values() for item in items]


def prepare():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    if not (PRE / "summary.json").exists():
        raise RuntimeError("first finish v344")
    parent = read(PARENT)
    eligible = {}
    for iid in parent["tasks"]:
        f = PRE / "generation" / "O" / iid / "boundary.json"
        if not f.exists():
            continue
        data = read(f)
        if data["decision"]["action"] != "CHANGE" or not data["gap"]:
            continue
        restore(data)
        eligible[iid] = dict(
            path=str(f.relative_to(ROOT)),
            sha256=digest(f),
            remaining=data["remaining"],
            gap=data["gap"],
            dims=data["decision"]["dims"],
        )
        if len(eligible) == 4:
            break
    ART.mkdir(exist_ok=True)
    if not eligible:
        write(ART / "no-eligible-pairs.json", dict(n=0))
        return
    jobs = [[iid, a] for iid in eligible for a in ("KEEP", "ADAPT")]
    write(
        PLAN,
        dict(
            parent,
            files={**parent["files"], "artifacts/local-v344/protocol.json": digest(PARENT)},
            main=["KEEP", "ADAPT"],
            tasks=list(eligible),
            jobs=jobs,
            selected=eligible,
            followup="Freeze after the index choice, with identical remaining budget and no further OSA calls. Original v344 workers are not pair branches.",
        ),
    )


def run(plan, iid, arm, slot):
    spec = plan["selected"][iid]
    f = ROOT / spec["path"]
    if digest(f) != spec["sha256"]:
        raise ValueError("changed boundary")
    data = read(f)
    t, states, mail = restore(data)
    folder = pilot.WORK / "generation" / arm / iid
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        spec["remaining"],
        plan["model"],
        plan["seed"],
    )
    controller = GraphWindow("frozen", folder)
    controller.restored_windows = set(map(tuple, data["windows"]))
    controller.restored_notices = data["notices"]
    controller.focal = data["focus"]
    choice = data["decision"] if arm == "ADAPT" else None
    end = resume(t, states, mail, model, folder, choice, coordinator=controller)
    write(folder / "terminal.json", dict(end, checkpoint=spec["sha256"]))
    write(folder / "organization.json", controller.final(t))


if __name__ == "__main__":
    operate(HERE, "v345", PLAN, prepare, run)
