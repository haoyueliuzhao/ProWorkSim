"""v356.2. One fresh attempt for each issue, arm and seed. No experience injection."""

# ruff: noqa: E402
from pathlib import Path
import os
import shutil
import sys
import time

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src"), str(ROOT / "tools")]
from native_v356 import (
    pilot,
    configure,
    base,
    read,
    write,
    digest,
    MODELS,
    TIERS,
    LIFETIME,
    CACHE,
    TURN,
    Local,
    execute,
    PANEL,
    serve,
    admission,
    PLAN as PREVIOUS,
)
from measure_v3562 import measure

PROFILE = "v356r2"
ART = ROOT / "artifacts/local-v356r2"
PLAN = ART / "protocol.json"
IPC = ROOT / "runs/v62"
SEEDS = (356, 357)
ARMS = {"A0": "S", "A1": "K", "A2": "O", "A3": "O"}


def task_for(iid, arm, order):
    t = base.public_task(PANEL, iid)
    control = next(c for c in read(PANEL)["controls"] if c["instance_id"] == iid)
    t.update(
        trial356=True,
        reliable=True,
        adaptive=True,
        contract_v354=True,
        panel3562=arm,
        opening_id_order=order,
        repo=control["repo"],
        factor="G01" if arm in ("A2", "A3") else "G00",
    )
    return t


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    old = read(PREVIOUS)
    controls = read(ART / "sdk.json")
    replay = read(ART / "replay.json")
    assert replay["rejected_hidden"] == 55 and replay["retained_valid"] == 155
    assert {
        r["arm"]
        for r in controls["rows"]
        if r["delivered"] and r["phases"][-1] == "last_opportunity"
    } == set(ARMS)
    tasks = old["tasks"]
    assert len(set(tasks)) == len(tasks) == 12
    for r in read(PANEL)["controls"]:
        assert r["ok"] and r["gold"] is True and r["empty"] is False and r["repo"]
    for i in tasks:
        assert all(task_for(i, g, old["id_orders"][i])["public_tests"] for g in ARMS)
    arms = {}
    jobs = []
    for j, seed in enumerate(SEEDS):
        for group in ARMS:
            arms[f"{group}_{seed}"] = dict(seed=seed, group=group)
        for n, iid in enumerate(tasks):
            for k in range(4):
                group = list(ARMS)[(n + k + 2 * j) % 4]
                jobs.append([iid, f"{group}_{seed}"])
    assert len(jobs) == len(set(map(tuple, jobs))) == 96
    files = {ROOT / name for name in old["files"]} | set(
        (ROOT / "src/proworksim_coding").glob("*.py")
    )
    files.update(
        [
            PREVIOUS,
            HERE,
            HERE.with_name("native_v356.py"),
            ART / "sdk.json",
            ART / "replay.json",
            HERE.with_name("measure_v3562.py"),
            HERE.with_name("check_v3562.py"),
            HERE.with_name("replay_v3562.py"),
        ]
    )
    plan = dict(
        tasks=tasks,
        jobs=jobs,
        arms=arms,
        seeds=SEEDS,
        settings="v356.2",
        sdk_files=old["sdk_files"],
        model=MODELS["Q"]["repo"],
        revision=MODELS["Q"]["revision"],
        context=131072,
        worker_output=32768,
        osa_output=6144,
        thinking=True,
        dtype="bfloat16",
        team_tokens=5000000,
        delivery_floor=2 * TURN,
        max_cards=4,
        host_admission="At most one added GPU per minute. 32 logical CPUs plus 12 for new work, previous memory/disk floors.",
        cache_tiers_mib=TIERS,
        attempts_per_cell=1,
        api=False,
        experience=False,
        cn=False,
        id_orders=old["id_orders"],
        design=dict(
            A0="OpenHands Agent plus common testing and closeout",
            A1="Fixed implementer with independent diagnosis and verification",
            A2="Full SELECT_TEAM + CONNECT_TEAM, dynamic priority only",
            A3="Compact participants + assignments + on-demand interaction, dynamic priority only",
        ),
        delivery="Two full request allowances protected from peers and scheduling. Same explicit owner finish locks exact tree. No automatic submission. Same public checks and official test versions.",
        comparison="A3-A2 first, matched by issue and seed. Two seeds within task. Report missing separately. Other arms diagnostic. Chosen size is observational.",
        development_gates=dict(
            first_pass_min=0.95,
            illegal_mutations=0,
            delivery_delta_min=0,
            token_delta="negative",
            contribution="review receipt and outcome chains; undefined for zero products",
            staffing="compare uncovered seats and repeated work by task; no causal claim",
        ),
        files={str(p.relative_to(ROOT)): digest(p) for p in sorted(files)},
    )
    write(PLAN, plan)
    print(len(jobs), "positions")


def generate(plan, iid, key, slot):
    folder = pilot.WORK / "generation" / key / iid
    spec = plan["arms"][key]
    group = spec["group"]
    task = task_for(iid, group, plan["id_orders"][iid])
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        plan["team_tokens"],
        plan["model"],
        spec["seed"],
    )
    model.fit_history = True
    model.transport_profile = plan["settings"]
    started = time.monotonic()
    try:
        term, t = execute(task, ARMS[group], model, folder)
        assert term["tokens"] == model.used <= model.budget
    finally:
        if folder.is_dir():
            write(
                folder / "arm.json",
                dict(**spec, seconds=time.monotonic() - started, logical=model.used),
            )


def headroom(n):
    # The rolling load already includes admitted services. Launch at most one additional card per minute.
    cores = os.cpu_count() or 1
    mem = int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0]) / 1024**2
    return (
        os.getloadavg()[0] < cores - 32 - 12
        and mem > 160 + 80 * n
        and shutil.disk_usage(ROOT).free > 100 * 1024**3
        and shutil.disk_usage(pilot.WORK).free > 190 * 1024**3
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
    for name, h in plan["sdk_files"].items():
        if digest(CACHE / "src/asyncode-sdk" / name) != h:
            raise ValueError(name)
    for name, h in plan["files"].items():
        if digest(ROOT / name) != h:
            raise ValueError(name)
    if op == "resume_empty":
        w = pilot.WORK
        if (
            not (w / "PAUSE").exists()
            or not (w / "metrics.json").exists()
            or any((w / "generation").iterdir())
            or any((w / "scores").iterdir())
            or any(w.glob("runtime-*"))
        ):
            raise ValueError("not an empty preflight")
        if (
            len((w / "progress.jsonl").read_text().splitlines()) != 1
            or read(w / "progress.jsonl")["event"] != "finished"
        ):
            raise ValueError("old queue attempted a job")
        archive = w / "empty-preflight"
        archive.mkdir()
        for name in ["started", "summary.json", "metrics.json", "progress.jsonl", "PAUSE"]:
            (w / name).rename(archive / name)
        return print(
            pilot.host.unit_start(
                pilot.UNIT + ".service",
                ["/usr/bin/python3", str(HERE), "queue"],
                1800,
                96,
                LIFETIME,
            )
        )
    if op == "launch":
        if not (ROOT / "runs/local-v356r1/summary.json").exists():
            raise RuntimeError("old queue active")
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFETIME)
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong IPC")
        return serve("v353", *args)
    if op == "queue":
        with (pilot.WORK / "started").open("x"):
            pilot.queue(
                plan,
                admission=lambda units: admission(units)[:1],
                capacity_check=headroom,
                lifetime=LIFETIME - 300,
            )
            return write(pilot.WORK / "metrics.json", measure(pilot.WORK, plan))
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
