"""Fixed pairs, no OSA calls, no history. Start only after the entire frozen v356.2 roster exits."""

# ruff: noqa: E402
from pathlib import Path
import os
import json
import sys
import time
import subprocess

HERE = Path(__file__).resolve()
CODE = HERE.parents[2]
DATA = Path.cwd()
sys.path[:0] = [str(HERE.parent), str(CODE / "src"), str(CODE / "tools")]
from native_v3562 import (
    pilot,
    read,
    write,
    digest,
    base,
    CACHE,
    configure,
    serve,
    admission,
    LIFETIME,
    Local,
    execute,
    task_for,
    headroom,
    PLAN as PARENT,
)
from native_v355 import PANEL
from measure_v3565 import measure

PROFILE = "v356r5"
ART = CODE / "artifacts/local-v3565"
PLAN = ART / "protocol.json"
IPC = DATA / "runs/v65"
ARMS = ("B0", "B1", "B2")


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    parent = read(PARENT)
    controls = ART.parent / "local-v3564/sdk.json"
    C = read(controls)
    assert C["model_calls"] == 0 and len({r["task"] for r in C["controls"]}) == 4
    for r in C["controls"]:
        assert all(
            r[k]
            for k in (
                "stale_excluded",
                "submitted",
                "visible_to_owner",
                "isolated",
                "read_full_file",
                "masked_first",
            )
        )
        assert r["tree"] == r["review"]["tree"]
    fixtures = ART.parent / "local-v3564/arms.json"
    rows = read(fixtures)["rows"]
    assert {x["group"] for x in rows if x["closed"]} == set(ARMS)
    assert any(
        set(x.get("forks", {})) == {"C0", "C1", "C2"} and len(set(x["forks"].values())) == 1
        for x in rows
    )
    jobs = []
    arms = {}
    for j, seed in enumerate(parent["seeds"]):
        for g in ARMS:
            arms[f"{g}_{seed}"] = dict(group=g, seed=seed)
        for i, task in enumerate(parent["tasks"]):
            for k in range(3):
                g = ARMS[(i + k + j) % 3]
                jobs.append([task, f"{g}_{seed}"])
    assert len(set(map(tuple, jobs))) == len(jobs) == 72
    files = {CODE / p for p in parent["files"]} | set((CODE / "src/proworksim_coding").glob("*.py"))
    files.update(
        [
            PARENT,
            fixtures,
            HERE.with_name("owner_v3566.py"),
            HERE.with_name("native_v3566.py"),
            HERE.with_name("check_v3565.py"),
            HERE,
            controls,
            HERE.with_name("measure_v3565.py"),
            HERE.with_name("check_v3564.py"),
        ]
    )
    info = {
        k: parent[k]
        for k in (
            "tasks",
            "model",
            "revision",
            "seeds",
            "dtype",
            "thinking",
            "context",
            "worker_output",
            "team_tokens",
            "delivery_floor",
            "max_cards",
            "api",
            "experience",
            "cn",
            "id_orders",
            "sdk_files",
            "attempts_per_cell",
            "delivery",
            "cache_tiers_mib",
        )
    }
    assert info["api"] is False and info["experience"] is False
    info.update(
        jobs=jobs,
        arms=arms,
        settings="v356.5",
        parent="local-v356r2",
        design=dict(
            B0="A1 prior private-start heuristic",
            B1="Inspection plus private readiness before opening inbox",
            B2="Inspection plus immutable assessment before opening inbox, then reconciliation",
        ),
        shared="Two fixed members A and B, same tools and candidate transfer. OSA off. No automatic restart.",
        primary="B2 minus B1; average matched deltas within each issue over both seeds before averaging across issues.",
        secondary="B1-B0, B2-B0. Unconfirmed private checks and self-reports are never proof of independent value.",
        downstream=dict(
            groups=["C0 withheld", "C1 report", "C2 same fields and versioned artifact"],
            conditions="Both pre-exchange records and a paired explicit report+attachment at first owner delivery. Exclude any prior exposure violation. Shared prefix charged once, not per arm.",
            max_pairs=24,
            selection="No access to grades or future events",
        ),
        capture="Only prospective first exposure, explicit report plus same-version attachment and both assessments. No grading-based selection.",
        files={str(f.relative_to(CODE)): digest(f) for f in sorted(files)},
    )
    ART.mkdir(exist_ok=True)
    write(PLAN, info)
    print("Frozen", len(jobs))


def generate(plan, iid, key, slot):
    spec = plan["arms"][key]
    folder = pilot.WORK / "generation" / key / iid
    task = task_for(iid, "A1", plan["id_orders"][iid])
    task.update(
        run_id=f"{PROFILE}/{key}/{iid}",
        evidence_arm=spec["group"],
        save_exchange=spec["group"] == "B2",
    )
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        plan["team_tokens"],
        plan["model"],
        spec["seed"],
    )
    model.fit_history = True
    model.transport_profile = plan["settings"]
    start = time.monotonic()
    try:
        term, _ = execute(task, "K", model, folder)
        assert term["tokens"] == model.used <= plan["team_tokens"]
    finally:
        if folder.is_dir():
            write(
                folder / "arm.json",
                dict(**spec, seconds=time.monotonic() - start, logical=model.used),
            )


def check(plan):
    for k, sha in plan["sdk_files"].items():
        if digest(CACHE / "src/asyncode-sdk" / k) != sha:
            raise ValueError(k)
    for k, sha in plan["files"].items():
        if digest(CODE / k) != sha:
            raise ValueError(k)


def parent_released(old):
    # The parent's final record follows scoring drain and release of every owned GPU service.
    entries = [
        json.loads(line)
        for line in (old / "progress.jsonl").read_text().splitlines()
        if line.endswith("}")
    ]
    if not entries or entries[-1]["event"] != "finished":
        return False
    active = set()
    for e in entries:
        if e["event"] == "loading":
            active.add(e["uid"])
        if e["event"] == "released":
            active.discard(e["uid"])
    return not active


def main(op, *args):
    if not os.getuid():
        raise PermissionError()
    os.umask(0o077)
    if not (DATA / "runs/benchmark-intake-20261130").is_dir():
        raise RuntimeError("run this entry from the primary project directory")
    configure(PROFILE, HERE)
    pilot.ROOT = pilot.host.ROOT = DATA
    pilot.RUN = base.RUN
    if op == "freeze":
        return freeze()
    plan = read(PLAN)
    check(plan)
    if op == "launch":
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFETIME)
    if op == "queue":
        with (pilot.WORK / "started").open("x"):
            old = DATA / "runs" / plan["parent"]
            pilot.log("waiting_for_parent", parent=plan["parent"])
            while not (old / "summary.json").is_file() or not parent_released(old):
                if (pilot.WORK / "PAUSE").exists():
                    return
                time.sleep(30)
            if (old / "PAUSE").exists() or len(read(old / "summary.json")) != 96:
                raise RuntimeError("parent paused or incomplete")
            check(plan)
            pilot.log("parent_released")
            pilot.queue(
                plan,
                admission=lambda units: admission(units)[:1],
                capacity_check=headroom,
                lifetime=LIFETIME - 300,
            )
            result = measure(pilot.WORK, plan)
            write(pilot.WORK / "metrics.json", result)
            if not (pilot.WORK / "PAUSE").exists() and not result["issues"]:
                subprocess.run(
                    [sys.executable, str(HERE.with_name("native_v3566.py")), "from_b"], check=True
                )
            else:
                pilot.log("followup_deferred", issues=result["issues"])
        return
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong socket directory")
        return serve("v353", *args)
    if op == "verify":
        print("verified", len(plan["jobs"]), pilot.ROOT, base.RUN, pilot.WORK)
        return
    iid, key, slot = args
    if [iid, key] not in plan["jobs"]:
        raise ValueError("not in roster")
    if op == "generate":
        return generate(plan, iid, key, slot)
    if op == "score":
        return base.scorer().score(iid, key, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
