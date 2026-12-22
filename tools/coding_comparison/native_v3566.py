"""Same owner, same remaining budget, same first evidence, three delivery modes."""

# ruff: noqa: E402
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve()
from native_v3565 import (
    DATA,
    PLAN as B_PLAN,
    pilot,
    base,
    read,
    write,
    digest,
    configure,
    serve,
    admission,
    headroom,
    LIFETIME,
    PANEL,
    Local,
    task_for,
    check,
    parent_released,
)
from owner_v3566 import branch
from measure_v3565 import measure

B = DATA / "runs/local-v356r5"
PROFILE = "v356r6"
IPC = DATA / "runs/v66"
ARMS = ("C0", "C1", "C2")
SELECTED = B / "paired_next.json"


def select(plan):
    # Selection never reads scores. A zero-eligible run is a reported outcome.
    result = dict(plan_hash=digest(B_PLAN), jobs=[], arms={}, points={}, excluded=[])
    for task, key in plan["jobs"]:
        spec = plan["arms"][key]
        if spec["group"] != "B2":
            continue
        seed = spec["seed"]
        src = B / "generation" / key / task
        f = src / "before_exchange.json"
        if not f.is_file():
            result["excluded"].append([task, key, "no_first_matched_packet"])
            continue
        point = read(f)
        if not (
            0 < point["remaining"] <= plan["team_tokens"] and point["run"] == f"v356r5/{key}/{task}"
        ):
            raise ValueError("foreign snapshot")
        result["points"][point["run"]] = dict(
            hash=digest(f),
            remaining=point["remaining"],
            tree=point["owner_state"]["candidate"]["tree"],
        )
        j = (len(result["points"]) - 1) % 3
        for arm in ARMS[j:] + ARMS[:j]:
            label = f"{arm}_{seed}"
            result["jobs"].append([task, label])
            result["arms"][label] = dict(group=arm, seed=seed)
    return result


def main(op, *args):
    if not os.getuid():
        raise PermissionError()
    os.umask(0o077)
    configure(PROFILE, HERE)
    pilot.ROOT = pilot.host.ROOT = DATA
    pilot.RUN = base.RUN
    plan = read(B_PLAN)
    check(plan)
    if op == "from_b":
        if SELECTED.exists() or not parent_released(B) or (B / "PAUSE").exists():
            raise ValueError("inactive or already screened")
        choice = select(plan)
        write(SELECTED, choice)
        if not choice["jobs"]:
            return
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFETIME)
    selected = read(SELECTED)
    if selected["plan_hash"] != digest(B_PLAN):
        raise ValueError("changed design")
    plan.update(jobs=selected["jobs"], arms=selected["arms"])
    if op == "queue":
        with (pilot.WORK / "started").open("x"):
            pilot.queue(
                plan,
                admission=lambda units: admission(units)[:1],
                capacity_check=headroom,
                lifetime=LIFETIME - 300,
            )
            write(pilot.WORK / "metrics.json", measure(pilot.WORK, plan))
        return
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong socket directory")
        return serve("v353", *args)
    task, key, slot = args
    if [task, key] not in plan["jobs"]:
        raise ValueError("unregistered continuation")
    if op == "score":
        return base.scorer().score(task, key, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    if op != "generate":
        raise ValueError(op)
    spec = plan["arms"][key]
    path = B / "generation" / f"B2_{spec['seed']}" / task / "before_exchange.json"
    point = read(path)
    if digest(path) != selected["points"][point["run"]]["hash"]:
        raise ValueError("snapshot changed")
    folder = pilot.WORK / "generation" / key / task
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        point["remaining"],
        plan["model"],
        spec["seed"],
    )
    model.transport_profile = "v356.6"
    model.fit_history = True
    started = time.monotonic()
    try:
        term, _ = branch(
            task_for(task, "A1", plan["id_orders"][task]), point, spec["group"], model, folder
        )
        assert term["tokens"] == model.used <= point["remaining"]
    finally:
        if folder.is_dir():
            write(
                folder / "arm.json",
                dict(
                    **spec,
                    logical=model.used,
                    seconds=time.monotonic() - started,
                    shared_prefix=plan["team_tokens"] - point["remaining"],
                    point=digest(path),
                ),
            )


if __name__ == "__main__":
    main(*sys.argv[1:])
