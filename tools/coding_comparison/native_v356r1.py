"""Drain the pinned v356 queue. Resume untouched cells and recover only owner-surface interruptions."""

# ruff: noqa: E402
from pathlib import Path
import os
import sys
import time

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from check_v356r1 import OLD, ART, ROOT, SOURCE, read, digest, failure, Actor
import native_v356 as original
from native_v356 import pilot, write, configure, LIFETIME, base, PANEL
from measure_v356 import cell, paired, summarize

PROFILE = "v356r1"
IPC = ROOT / "runs/r6"
PLAN = ART / "protocol.json"
CONTROL = ART / "controls.json"
FIX = "src/proworksim_coding/runtime_contract.py"


def history():
    import json

    return [
        json.loads(s) for s in (OLD / "progress.jsonl").read_text().splitlines() if s.endswith("}")
    ]


def admission(units):
    active = {}
    for e in history():
        if e["event"] == "loading":
            active[e["uid"]] = e
        elif e["event"] == "released":
            active.pop(e["uid"], None)
    return original.admission({**active, **units})


def source(name):
    return SOURCE / name[4:] if name.startswith("src/proworksim_coding/") else ROOT / name


def validate(plan):
    if (
        Path(sys.modules[Actor.__module__].__file__).resolve()
        != (SOURCE / "proworksim_coding/actor.py").resolve()
    ):
        raise ValueError("unexpected SDK wrapper")
    for name, h in plan["files"].items():
        if digest(source(name)) != h:
            raise ValueError(name)
    for name, h in plan["sdk_files"].items():
        if digest(original.CACHE / "src/asyncode-sdk" / name) != h:
            raise ValueError(name)


def started():
    return [[e["task"], e["arm"]] for e in history() if e["event"] == "generate"]


def freeze():
    if PLAN.exists() or not (OLD / "PAUSE").is_file():
        raise ValueError("need paused parent and fresh revision")
    prior = read(original.PLAN)
    dispatched = started()
    if len(set(map(tuple, dispatched))) != len(dispatched) or any(
        job not in prior["jobs"] for job in dispatched
    ):
        raise ValueError("unexpected parent attempts")
    raw = read(CONTROL)
    assert raw["sdk"]["reply_sent"] and raw["sdk"]["finish_exported"] and raw["cases"]
    assert all(c["reproduced"] and [c["task"], c["arm"]] in dispatched for c in raw["cases"])
    files = dict(prior["files"])
    files[FIX] = digest(source(FIX))
    assert files[FIX] != prior["files"][FIX]
    for path in (HERE, HERE.with_name("check_v356r1.py"), CONTROL, original.PLAN):
        files[str(path.relative_to(ROOT))] = digest(path)
    plan = dict(
        prior,
        files=files,
        parent_started=dispatched,
        revision_scope="Only preserve capability text during owner closeout. Original server configuration, generation settings, tasks and seeds.",
        recovery="One independent retry only for a recorded owner_window reply/attachment capability drift interruption with no terminal or score. Replay the original sealed opening, charge it once physically. Keep the interrupted branch and cost separately.",
        worker_revision="v356.1",
        jobs=[job for job in prior["jobs"] if job not in dispatched],
    )
    validate(plan)
    write(PLAN, plan)
    print("Unstarted:", len(plan["jobs"]), "Parent attempts:", len(dispatched))


def old_opening(iid, seed):
    p = OLD / "opening" / str(seed) / iid
    h = read(p / "sealed.json")
    if h["seed"] != seed or digest(p / "boundary.json") != h["hash"]:
        raise ValueError("changed original opening")
    return p, h


def recoverable(plan, iid, arm):
    if [iid, arm] not in plan["parent_started"] or plan["arms"][arm]["group"] != "M0":
        return None
    d = OLD / "generation" / arm / iid
    if any(
        p.exists() for p in [d / "terminal.json", d / "prediction.json", OLD / "scores" / arm / iid]
    ):
        return None
    case = failure(d)
    if not case:
        return None
    _, h = old_opening(iid, plan["arms"][arm]["seed"])
    used = read(d / "interruption.json")["tokens"]
    assert used + case["remaining"] == plan["team_tokens"] and used >= h["tokens"]
    return dict(case, opening=h, aborted_branch_tokens=used - h["tokens"])


def dispatch(plan):
    if not (OLD / "PAUSE").exists() or started() != plan["parent_started"]:
        raise ValueError("original dispatch changed")
    closed = {(e["task"], e["arm"]) for e in history() if e["event"] == "generate_end"}
    if any(
        (i, a) not in closed for i, a in plan["parent_started"] if plan["arms"][a]["group"] == "M0"
    ):
        return None
    retries = [x for i, a in plan["parent_started"] if (x := recoverable(plan, i, a))]
    jobs = [[x["task"], x["arm"]] for x in retries] + plan["jobs"]
    assert len(set(map(tuple, jobs))) == len(jobs)
    return dict(jobs=jobs, retries=retries)


def generate(plan, iid, arm, slot):
    if [iid, arm] in plan["parent_started"]:
        case = next(x for x in plan["retries"] if (x["task"], x["arm"]) == (iid, arm))
        if case != recoverable(plan, iid, arm):
            raise ValueError("recovery evidence changed")
        seed = plan["arms"][arm]["seed"]
        src, _ = old_opening(iid, seed)
        dest = pilot.WORK / "opening" / str(seed) / iid
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.symlink_to(src.resolve(), target_is_directory=True)
    elif (OLD / "generation" / arm / iid).exists() or (OLD / "scores" / arm / iid).exists():
        raise ValueError("already attempted")
    original.generate(plan, iid, arm, slot)


def report(plan):
    retry = {(c["task"], c["arm"]): c for c in plan["retries"]}
    rows = []
    for iid, arm in read(original.PLAN)["jobs"]:
        revised = [iid, arm] in plan["jobs"]
        row = cell(pilot.WORK if revised else OLD, iid, arm, plan["arms"][arm])
        r = retry.get((iid, arm))
        row.update(recovered=bool(r), revision=PROFILE if revised else "v356")
        if r and row["closed"]:
            meta = read(pilot.WORK / "generation" / arm / iid / "arm.json")
            assert meta["opening"] == r["opening"]
        rows.append(row)
    total = sum(x["tokens"] for x in rows)
    extra = sum(c["aborted_branch_tokens"] for c in retry.values())
    write(
        pilot.WORK / "metrics.json",
        dict(
            rows=rows,
            original_interruptions=plan["retries"],
            logical_tokens=total,
            aborted_branch_tokens=extra,
            physical_tokens_with_retries=total + extra,
            groups={g: summarize([x for x in rows if x["group"] == g]) for g in ("S0", "M0", "P2")},
            paired={
                f"{a}-{b}": {k: paired(rows, a, b, k) for k in ("code", "delivery", "success")}
                for a, b in (("M0", "S0"), ("P2", "S0"), ("M0", "P2"))
            },
            ADPR=None,
            DRS=None,
        ),
    )


def main(op, *args):
    if not os.getuid():
        raise PermissionError()
    os.umask(0o077)
    configure(PROFILE, HERE)
    pilot.RUN = base.RUN
    if op == "freeze":
        return freeze()
    plan = read(PLAN)
    validate(plan)
    if op == "launch":
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFETIME)
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong model path")
        return original.serve("v353", *args)
    manifest = pilot.WORK / "dispatch.json"
    if op == "queue":
        with (pilot.WORK / "started").open("x"):
            while (picked := dispatch(plan)) is None:
                time.sleep(10)
            write(manifest, picked)
            plan.update(picked)
            pilot.queue(plan, admission=admission, lifetime=LIFETIME - 300)
            return report(plan)
    plan.update(read(manifest))
    if op == "report":
        return report(plan)
    iid, arm, slot = args
    if [iid, arm] not in plan["jobs"]:
        raise ValueError("unregistered cell")
    if op == "generate":
        return generate(plan, iid, arm, slot)
    if op == "score":
        return base.scorer().score(iid, arm, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
