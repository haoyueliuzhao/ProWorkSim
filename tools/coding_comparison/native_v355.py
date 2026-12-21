"""Four matched arms, one shared live opening per new development task."""

# ruff: noqa: E402
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src"), str(ROOT / "tools")]
from native_v353 import (
    pilot,
    base,
    admission,
    shared,
    serve,
    configure,
    digest,
    write,
    read,
    FACTORS,
    Local,
    execute,
    TIERS,
    MODELS,
    LIFETIME,
)
from proworksim_coding.decision_contract import VERSION

PROFILE = "v355"
ART = ROOT / "artifacts/local-v355"
PANEL = ART / "qualified.json"
PLAN = ART / "protocol.json"
IPC = ROOT / "runs/v5"
CHECK = ROOT / "artifacts/local-v354c/audit.json"
SEED = 355


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    audit = read(CHECK)
    assert len(audit["rows"]) == 12 and audit["conflict"]["status"] in ("retained", "withdrawn")
    panel = read(PANEL)
    tasks = [x["instance_id"] for x in panel["rows"]]
    design = read(ART.parent / "local-v355-design/panel.json")
    assert len(set(tasks)) == len(tasks) == 12
    assert not (
        set(tasks) & (set(design["historical"]) | {r["instance_id"] for r in design["reserve"]})
    )
    assert tasks == [c["instance_id"] for c in panel["controls"]]
    for c in panel["controls"]:
        assert c["ok"] and c["gold"] is True and c["empty"] is False and c["repo"]
        assert base.public_task(PANEL, c["instance_id"])["public_tests"]
    # Four distinct issues enter each wave. Rotate arm position within every issue.
    arms = {
        g: dict(condition=g, seed=SEED, structure=s, schedule=d) for g, (s, d) in FACTORS.items()
    }
    jobs = []
    for i in range(0, len(tasks), 4):
        for phase in range(4):
            for j in range(4):
                jobs.append([tasks[i + j], list(arms)[(phase + j + i // 4) % 4]])
    assert len({tuple(x) for x in jobs}) == len(jobs) == 48
    sources = [
        HERE,
        PANEL,
        CHECK,
        ART / "controls.json",
        ART / "supplement/controls.json",
        ART.parent / "local-v355-design/panel.json",
        *sorted((ROOT / "src/proworksim_coding").glob("*.py")),
    ]
    sources.extend(
        HERE.with_name(name + ".py")
        for name in (
            "prepare_v355",
            "supplement_v355",
            "measure_v355",
            "measure_v351",
            "measure_v353",
            "native_v353",
            "native_v351",
            "native_v347",
            "native_v340",
            "native_v339",
            "prepare_v353",
            "prepare_v347",
            "prepare_v335",
            "queue_local_v326",
            "peer_trial_v326",
            "serve_local_v318",
            "submission_parser_v320",
            "score_verified25",
            "score_transport_local_v318",
            "verified_test_integrity",
        )
    )
    write(
        PLAN,
        dict(
            version=VERSION,
            model=MODELS["Q"]["repo"],
            revision=MODELS["Q"]["revision"],
            seed=SEED,
            thinking=True,
            dtype="bfloat16",
            context=131072,
            worker_output=32768,
            osa_output=6144,
            team_tokens=5000000,
            experience=False,
            cn=False,
            api=False,
            attempts_per_cell=1,
            max_cards=4,
            cache_tiers_mib=TIERS,
            arms=arms,
            tasks=tasks,
            jobs=jobs,
            id_orders={t: ("ABCD", "BCDA", "CDAB", "DABC")[i % 4] for i, t in enumerate(tasks)},
            opening="One canonical sealed opening shared by all arms. Rotate displayed ID order by task; no change to permissions or team budget.",
            primary="Explicit owner finish AND resolved. Report successes / 12 planned, missing separately. Paired comparison only on complete blocks. No confirmation claim.",
            secondary="Code, selection, receipts, post-integration retention, same-tree checks, repeated views, time and token cost. No predeclared ADPR/DRS on Verified.",
            files={str(p.relative_to(ROOT)): digest(p) for p in sources},
        ),
    )


def generate(plan, iid, arm, slot):
    folder = pilot.WORK / "generation" / arm / iid
    task = base.public_task(PANEL, iid)
    task.update(
        adaptive=True,
        reliable=True,
        contract_v354=True,
        opening_id_order=plan["id_orders"][iid],
        repo=next(x["repo"] for x in read(PANEL)["controls"] if x["instance_id"] == iid),
    )
    seed = plan["seed"]
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        plan["team_tokens"],
        plan["model"],
        seed,
    )
    point, meta = shared(task, seed, model, pilot.WORK / "opening" / str(seed) / iid)
    if point["timeline"]["task"]["opening_id_order"] != task["opening_id_order"]:
        raise ValueError("wrong opening")
    model.fit_history = True
    started = time.monotonic()
    try:
        execute(task, arm, model, folder, boundary=point)
    finally:
        if folder.is_dir():
            write(
                folder / "arm.json",
                dict(
                    seed=seed,
                    opening=meta,
                    seconds_after_fork=time.monotonic() - started,
                    logical=model.used,
                    physical_worker_branch=model.used - meta["tokens"],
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
    for name, h in plan["files"].items():
        if digest(ROOT / name) != h:
            raise ValueError(name)
    if op == "launch":
        if not (ROOT / "runs/local-v354c/summary.json").is_file():
            raise ValueError("previous cohort active")
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFETIME)
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong socket directory")
        return serve("v353", *args)
    if op == "queue":
        with (pilot.WORK / "started").open("x"):
            pilot.queue(plan, admission=admission, lifetime=LIFETIME - 300)
        from measure_v355 import measure

        write(pilot.WORK / "metrics.json", measure(pilot.WORK, plan))
        return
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
