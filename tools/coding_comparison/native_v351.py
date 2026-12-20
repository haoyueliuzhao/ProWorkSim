"""Same opening, two independent branches. Real inference under the existing user-level queue."""

# ruff: noqa: E402
import sys
import os
from pathlib import Path
import fcntl
import time
import subprocess

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src"), str(ROOT / "tools")]
from native_v347 import (
    pilot,
    configure,
    serve,
    admission,
    LIFETIME,
    read,
    write,
    digest,
    MODELS,
    TIERS,
)
from prepare_v351 import ART, PANEL, base
from proworksim_coding.flow_runtime import execute, opening, restore
from proworksim_coding.adaptive import POLICY
from proworksim_coding.model import Local

CHECK = ROOT / "artifacts/local-v350/sdk.json"
CONTROLS = ART / "controls.json"


def freeze(path):
    if path.exists():
        raise FileExistsError(path)
    check = read(CHECK)
    assert check["same_initial_context"] and check["arms"]["D"]["osa_received"]
    ctrl = read(CONTROLS)
    tasks = [x["instance_id"] for x in ctrl if x["ok"]]
    assert len(tasks) == len(set(tasks)) == 12 and len({i.split("__")[0] for i in tasks}) >= 8
    assert all(x["gold"] is True and x["empty"] is False and x["repo"] for x in ctrl if x["ok"])
    spec = read(PANEL)
    repeat = [tasks[i - 1] for i in spec["repeat_positions"]]
    jobs = []
    for suffix, block in [("", tasks), ("2", repeat)]:
        for i, iid in enumerate(block):
            order = ("IDSK", "KSDI", "DIKS", "SKID")[i % 4]
            jobs.extend([iid, a + suffix] for a in order)
    files = [HERE, CONTROLS, CHECK, PANEL, *sorted((ROOT / "src/proworksim_coding").glob("*.py"))]
    files.extend(
        HERE.with_name(k + ".py")
        for k in (
            "native_v351m",
            "prepare_v351",
            "prepare_v347",
            "native_v347",
            "native_v339",
            "native_v340",
            "queue_local_v326",
            "serve_local_v318",
            "peer_trial_v326",
            "score_verified25",
            "score_transport_local_v318",
            "prepare_v335",
            "measure_v351",
        )
    )
    write(
        path,
        dict(
            tasks=tasks,
            jobs=jobs,
            repeat=repeat,
            seed=318,
            repeat_seed=319,
            model=MODELS["Q"]["repo"],
            revision=MODELS["Q"]["revision"],
            dtype="bfloat16",
            thinking=True,
            context=131072,
            worker_output=32768,
            osa_output=6144,
            team_tokens=5000000,
            experience=False,
            cn=False,
            api=False,
            attempts_per_cell=1,
            arms={
                a + s: desc
                for a, desc in dict(
                    S="single",
                    K="fixed complementary pair",
                    I="frozen OSA opening",
                    D="same opening, dynamic",
                ).items()
                for s in ("", "2")
            },
            opening="One serialized SDK checkpoint per task/seed. Equal logical charge. Count opening once in physical total. Include fallback.",
            followup="First two distinct primary D checkpoint tasks in panel order with >=250k tokens and D7 valid in both rosters. Same requested schedule and selected events in both, no later OSA. No outcome selection.",
            selection=spec["selection"],
            max_cards=4,
            cache_tiers_mib=TIERS,
            policy=POLICY,
            files={str(p.relative_to(ROOT)): digest(p) for p in files},
        ),
    )


def paired(plan, path):
    if path.exists():
        raise FileExistsError(path)
    parent = pilot.WORK
    selected = {}
    for iid in plan["tasks"]:
        f = parent / "generation" / "D" / iid / "boundary.json"
        if not f.exists():
            continue
        point = read(f)
        t, _, _ = restore(point)
        d = point["decision"]
        if point["remaining"] < 250000 or not point["gap"] or "D7" not in d["dims"]:
            continue
        if not set(d["order"]) <= set(t.package):
            continue
        if not d["order"] and d["focus_events"] and t.plan["integrator"] != d["plan"]["integrator"]:
            continue
        if any(
            x["wait"] == "hard"
            for p in [*t.plan["team"], *d["plan"]["team"]]
            if p["member"] in d["order"]
            for x in p["needs"]
        ):
            continue
        selected[iid] = dict(
            path=str(f), sha256=digest(f), remaining=point["remaining"], dims=d["dims"]
        )
        if len(selected) == 2:
            break
    path.parent.mkdir(exist_ok=True)
    write(
        path,
        dict(
            plan,
            tasks=list(selected),
            jobs=[[i, a] for i in selected for a in ("D7", "FULL")],
            selected=selected,
            repeat=[],
            arms={"D7": "schedule only", "FULL": "same schedule plus structure"},
        ),
    )
    return bool(selected)


def shared(task, seed, model, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / (path.name + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not path.exists():
            start = time.time()
            builder = Local(model.path, path, model.budget, model.model, seed)
            point = opening(task, builder, path)
            assert point["remaining"] == model.budget - builder.used
            write(
                path / "sealed.json",
                dict(
                    hash=digest(path / "boundary.json"),
                    seed=seed,
                    tokens=builder.used,
                    seconds=time.time() - start,
                ),
            )
        meta = read(path / "sealed.json")
        if meta["seed"] != seed or digest(path / "boundary.json") != meta["hash"]:
            raise ValueError("unsealed start")
        data = read(path / "boundary.json")
        model.used = meta["tokens"]
        return data, meta


def generate(plan, iid, arm, slot):
    folder = pilot.WORK / "generation" / arm / iid
    task = base.public_task(PANEL, iid)
    task.update(
        adaptive=True, repo=next(x["repo"] for x in read(CONTROLS) if x["instance_id"] == iid)
    )
    sock = pilot.WORK / f"runtime-Q-{slot}/inference.sock"
    seed = plan["repeat_seed"] if arm.endswith("2") else plan["seed"]
    point = None
    meta = {}
    if arm in ("D7", "FULL"):
        src = plan["selected"][iid]
        path = Path(src["path"])
        if digest(path) != src["sha256"]:
            raise ValueError("checkpoint changed")
        point = read(path)
        model = Local(sock, folder, point["remaining"], plan["model"], seed)
        mode = arm
    else:
        mode = arm[0]
        model = Local(sock, folder, plan["team_tokens"], plan["model"], seed)
        if mode in ("I", "D"):
            point, meta = shared(task, seed, model, pilot.WORK / "opening" / str(seed) / iid)
    model.fit_history = True
    began = time.time()
    try:
        execute(task, mode, model, folder, boundary=point)
    finally:
        if folder.is_dir():
            write(
                folder / "arm.json",
                dict(
                    seed=seed,
                    opening=meta,
                    seconds_after_fork=time.time() - began,
                    logical=model.used,
                    physical_worker_branch=model.used - meta.get("tokens", 0),
                ),
            )


def main(op, *args):
    if not os.getuid():
        raise ValueError("ordinary user only")
    os.umask(0o077)
    profile = "v351m" if Path(sys.argv[0]).stem.endswith("351m") else "v351"
    configure(profile, HERE.with_name("native_" + profile + ".py"))
    pilot.RUN = base.RUN
    pilot.resources.WORK = ROOT / "runs/local-v326r1"
    path = ROOT / "artifacts" / ("local-" + profile) / "protocol.json"
    if op == "freeze" and profile == "v351":
        return freeze(path)
    plan = read(path)
    for p, h in plan["files"].items():
        if digest(ROOT / p) != h:
            raise ValueError("frozen source changed " + p)
    if op == "launch":
        return pilot.launch(lifetime=LIFETIME)
    if op == "serve":
        return serve(profile, *args)
    if op == "queue":
        pilot.queue(plan, admission=admission, lifetime=LIFETIME - 300)
        from measure_v351 import measure

        write(pilot.WORK / "metrics.json", measure(pilot.WORK, plan))
        if (
            profile == "v351"
            and not (pilot.WORK / "PAUSE").exists()
            and paired(plan, ART.with_name("local-v351m") / "protocol.json")
        ):
            subprocess.run(
                [sys.executable, str(HERE.with_name("native_v351m.py")), "launch"], check=True
            )
        return
    iid, arm, slot = args
    if [iid, arm] not in plan["jobs"]:
        raise ValueError("unknown job")
    if op == "generate":
        return generate(plan, iid, arm, slot)
    if op == "score":
        return base.scorer().score(iid, arm, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
