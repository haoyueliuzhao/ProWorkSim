"""Separate BUILD verification on four public tasks, never overwrite or select queue openings."""

# ruff: noqa: E402
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src")]
from native_v353 import PLAN, CONTROLS, PANEL, read, write, digest, base
from proworksim_coding.opening_contract import OpeningModel
from proworksim_coding.flow_runtime import opening
from proworksim_coding.coordination import edges

ART = ROOT / "artifacts/local-v353r1"
OLD = ROOT / "runs/local-v353"
DIAG = ROOT / "runs/v353r1-routing-check"


def public(iid):
    task = base.public_task(PANEL, iid)
    task.update(
        adaptive=True,
        reliable=True,
        repo=next(r["repo"] for r in read(CONTROLS) if r["instance_id"] == iid),
    )
    return task


def revision():
    return {
        str(p.relative_to(ROOT)): digest(p)
        for p in (HERE, ROOT / "src/proworksim_coding/opening_contract.py", PLAN)
    }


def check(item):
    iid, slot = item
    spec = read(PLAN)
    path = DIAG / iid
    model = OpeningModel(
        OLD / f"runtime-Q-{slot}/inference.sock", path, spec["team_tokens"], spec["model"], 320
    )
    start = time.monotonic()
    boundary = opening(public(iid), model, path)
    t = boundary["timeline"]
    records = [
        json.loads(line) for line in (path / "opening-review.jsonl").read_text().splitlines()
    ]
    assessments = [e for e in t["events"] if e["event_type"] == "assessment"]
    assert [a["request"] for a in assessments] == [r["request"] for r in records]
    assert (
        model.used
        == sum(a["tokens"] for a in assessments)
        == spec["team_tokens"] - boundary["remaining"]
    )
    for r, a in zip(records, assessments):
        r.update(status=a["status"], reason=a.get("reason"), tokens=a["tokens"])
    result = dict(
        task=iid,
        seed=320,
        attempts=records,
        accepted=assessments[-1]["status"] == "accepted",
        plan=t["plan"],
        routes=sorted(edges(t["plan"])),
        tokens=model.used,
        seconds=round(time.monotonic() - start, 2),
        boundary_hash=digest(path / "boundary.json"),
    )
    write(path / "check.json", result)
    print(iid, result["accepted"], records, flush=True)
    return result


def main(slots):
    os.umask(0o077)
    spec = read(PLAN)
    for p, h in spec["files"].items():
        if digest(ROOT / p) != h:
            raise ValueError(p)
    DIAG.mkdir()
    tasks = spec["tasks"][:4]
    if not slots or len(slots) != len(set(slots)) or not set(slots) <= set("0123"):
        raise ValueError("expected distinct local v353 slots")
    frozen = revision()
    write(DIAG / "manifest.json", dict(files=frozen, tasks=tasks, seed=320, slots=slots))
    with ThreadPoolExecutor(len(slots)) as pool:
        rows = list(pool.map(check, [(iid, slots[i % len(slots)]) for i, iid in enumerate(tasks)]))
    assert revision() == frozen
    ART.mkdir(exist_ok=True)
    write(
        ART / "routing.json",
        dict(files=frozen, cases=rows, physical_tokens=sum(r["tokens"] for r in rows)),
    )


if __name__ == "__main__":
    main(sys.argv[1:])
