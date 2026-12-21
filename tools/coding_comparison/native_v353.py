"""Four logical teams per shared issue/seed checkpoint. New runs use independent seed pairs."""

# ruff: noqa: E402
import os
import sys
import time
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src"), str(ROOT / "tools")]
from native_v351 import shared
from native_v347 import (
    pilot,
    configure,
    serve,
    LIFETIME,
    read,
    write,
    digest,
    MODELS,
    TIERS,
)
from prepare_v353 import ART, PANEL, base
from proworksim_coding.flow_runtime import execute
from proworksim_coding.model import Local
from proworksim_coding.reliability import FACTORS

CONTRACT = ART.parent / "local-v352r"
CONTROLS = ART / "controls.json"
PROFILE = "v353"
PLAN = ART / "protocol.json"


def admission(units):
    # Avoid adding a long-running replica to a card already occupied by a compute job.
    try:
        lines = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=index,utilization.gpu", "--format=csv,noheader,nounits"],
            timeout=10,
            text=True,
        ).splitlines()
        available = {int(i) for i, pct in (line.split(",") for line in lines) if int(pct) < 90}
        # Filter before truncation so high-memory busy cards cannot hide a free one.
        from native_v347 import devices, reserved

        free = devices()
        blocked = reserved() | {u["card"] for u in units.values()}
        return sorted((available & set(free)) - blocked, key=lambda i: -free[i][0])[
            : max(0, 4 - len(blocked))
        ]
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        pilot.log("capacity_probe_unavailable", reason=str(exc)[:150])
        return []


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    check = read(CONTRACT / "sdk.json")
    replay = read(CONTRACT / "replay.json")
    wait = read(CONTRACT / "wait-sdk.json")
    assert (
        wait["unrelated_presented_while_waiting"]
        and wait["required_released"]
        and wait["low_budget_owner_only"]
    )
    assert read(CONTRACT / "admission.json")["reviewed_cases"] == 7
    assert check["same_initial_context"] and all(
        check["arms"][k]["status"] == "DELIVERED" for k in FACTORS
    )
    assert replay["sphinx"]["producer_report_releases_wait"] and len(replay["closeout"]) == 4
    assert not replay["surface"]["new_immediate"] and not replay["surface"]["new_unavailable_reply"]
    spec = read(PANEL)
    ctrl = read(CONTROLS)
    tasks = [r["instance_id"] for r in ctrl if r["ok"]]
    assert len(set(tasks)) == len(tasks) == 12 and all(
        r["gold"] is True and r["empty"] is False and r["repo"] for r in ctrl if r["ok"]
    )
    assert tasks == [r["instance_id"] for r in spec["rows"][:12]]
    slots = {}
    jobs = []
    for seed in spec["seeds"]:
        for i, iid in enumerate(tasks):
            order = list(FACTORS)
            shift = (i + 2 * (seed - spec["seeds"][0])) % 4
            for arm in order[shift:] + order[:shift]:
                key = f"{arm}-{seed}"
                slots[key] = dict(
                    condition=arm, seed=seed, structure=FACTORS[arm][0], schedule=FACTORS[arm][1]
                )
                jobs.append([iid, key])
    assert len(jobs) == 96 and len({tuple(j) for j in jobs}) == 96
    files = [
        HERE,
        CONTROLS,
        PANEL,
        ART / "power.json",
        *sorted(CONTRACT.glob("*.json")),
        *sorted((ROOT / "src/proworksim_coding").glob("*.py")),
    ]
    files.extend(
        HERE.with_name(name + ".py")
        for name in (
            "measure_v351",
            "measure_v353",
            "power_v353",
            "native_v351",
            "native_v347",
            "native_v339",
            "native_v340",
            "prepare_v353",
            "prepare_v347",
            "prepare_v351",
            "prepare_v335",
            "queue_local_v326",
            "serve_local_v318",
            "peer_trial_v326",
            "score_verified25",
            "score_transport_local_v318",
            "verified_test_integrity",
            "probes_v346",
        )
    )
    write(
        PLAN,
        dict(
            tasks=tasks,
            jobs=jobs,
            arms=slots,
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
            max_cards=4,
            skip_saturated_gpu_percent=90,
            cache_tiers_mib=TIERS,
            primary="Explicit owner finish, bound export and resolved. Separately report official code and SDK closure.",
            opening="One opening checkpoint per issue and seed, charged to every logical team. Include all fallbacks.",
            analysis="Complete paired task-seed blocks; average two seeds per task. Unresolved cells retained. Report both empirical differences and cost sensitivities; no confirmatory significance.",
            files={str(p.relative_to(ROOT)): digest(p) for p in files},
        ),
    )


def generate(plan, iid, key, slot):
    folder = pilot.WORK / "generation" / key / iid
    task = base.public_task(PANEL, iid)
    task.update(
        adaptive=True,
        reliable=True,
        repo=next(r["repo"] for r in read(CONTROLS) if r["instance_id"] == iid),
    )
    spec = plan["arms"][key]
    seed = spec["seed"]
    sock = pilot.WORK / f"runtime-Q-{slot}/inference.sock"
    model = Local(sock, folder, plan["team_tokens"], plan["model"], seed)
    point, meta = shared(task, seed, model, pilot.WORK / "opening" / str(seed) / iid)
    model.fit_history = True
    started = time.time()
    try:
        execute(task, spec["condition"], model, folder, boundary=point)
    finally:
        if folder.is_dir():
            write(
                folder / "arm.json",
                dict(
                    seed=seed,
                    opening=meta,
                    seconds_after_fork=time.time() - started,
                    logical=model.used,
                    physical_worker_branch=model.used - meta["tokens"],
                ),
            )


def main(op, *args):
    if not os.getuid():
        raise ValueError("ordinary user only")
    os.umask(0o077)
    configure(PROFILE, HERE)
    pilot.RUN = base.RUN
    pilot.resources.WORK = ROOT / "runs/local-v326r1"
    if op == "freeze":
        return freeze()
    plan = read(PLAN)
    for path, h in plan["files"].items():
        if digest(ROOT / path) != h:
            raise ValueError("frozen source changed " + path)
    if op == "launch":
        return pilot.launch(lifetime=LIFETIME)
    if op == "serve":
        return serve(PROFILE, *args)
    if op == "queue":
        pilot.queue(plan, admission=admission, lifetime=LIFETIME - 300)
        from measure_v353 import measure

        write(pilot.WORK / "metrics.json", measure(pilot.WORK, plan))
        return
    iid, key, slot = args
    if [iid, key] not in plan["jobs"]:
        raise ValueError("not in plan")
    if op == "generate":
        return generate(plan, iid, key, slot)
    if op == "score":
        return base.scorer().score(iid, key, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
