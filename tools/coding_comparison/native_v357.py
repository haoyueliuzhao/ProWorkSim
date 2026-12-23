"""Ten fresh development issues, one S/F/D block each, on the local OpenHands pool."""

# ruff: noqa: E402
from collections import Counter
from pathlib import Path
import os
import sys
import time

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v3569 import (
    CODE,
    DATA,
    Local,
    pilot,
    configure,
    serve,
    admission,
    capacity,
    read,
    write,
    digest,
    CACHE,
    measure,
)
from prepare_v357 import ART, PANEL, base
from proworksim_coding.delegation import run, POLICY
from proworksim_coding.partner_policy import FIRST, ACTIVE

PLAN = ART / "protocol.json"
PROFILE = "v357r1"
IPC = DATA / "runs/v57"
LIFE = 86400


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    previous = read(ART.parent / "local-v35612/protocol.json")
    controls = read(ART / "controls.json")
    panel = read(PANEL)
    allowed = {
        r["instance_id"]
        for r in controls
        if r["ok"] and r["repo"] and r["gold"] is True and r["empty"] is False
    }
    tasks = [row["instance_id"] for row in panel["rows"] if row["instance_id"] in allowed]
    assert len(allowed) == len(tasks) == 10 and all(
        base.public_task(PANEL, i)["public_tests"] for i in tasks
    )
    assert read(ART / "sdk.json")["restored_wait"]
    assert not any(previous[k] for k in ("api", "cn", "experience"))
    jobs = [[iid, "SFD"[(i + k) % 3]] for i, iid in enumerate(tasks) for k in range(3)]
    sources = [
        HERE,
        PANEL,
        ART / "controls.json",
        ART / "sdk.json",
        *sorted((CODE / "src/proworksim_coding").glob("*.py")),
    ]
    sources.extend(
        HERE.with_name(name + ".py")
        for name in (
            "prepare_v357",
            "prepare_v347",
            "native_v3569",
            "native_v347",
            "native_v340",
            "native_v339",
            "queue_local_v326",
            "serve_local_v318",
            "peer_trial_v326",
            "prepare_v335",
            "score_verified25",
            "score_transport_local_v318",
            "verified_test_integrity",
            "measure_v3569",
            "measure_v356",
        )
    )
    plan = {
        k: previous[k]
        for k in (
            "model",
            "revision",
            "team_tokens",
            "worker_output",
            "context",
            "dtype",
            "thinking",
            "api",
            "experience",
            "cn",
            "sdk_files",
            "max_cards",
            "delivery_floor",
        )
    }
    plan.update(
        profile=PROFILE,
        seed=35701,
        tasks=tasks,
        jobs=jobs,
        files={str(p.relative_to(CODE)): digest(p) for p in sources},
        arms=dict(
            S="Native OpenHands A",
            F="A + independent B",
            D="Same as F with live OSA KEEP / REASSIGN / END_B",
        ),
        prompts=dict(first=FIRST, active=ACTIVE, osa=POLICY),
        primary="D-S and D-F on paired correct deliveries, official code pass separate. Include failed usage, report unknowns, no automatic resampling.",
        selection=panel["selection"],
        repositories=Counter(i.split("__")[0] for i in tasks),
    )
    assert plan["max_cards"] == 4 and plan["team_tokens"] == 5000000
    write(PLAN, plan)
    print(tasks)


def generate(plan, iid, key, slot):
    folder = pilot.WORK / "generation" / key / iid
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock",
        folder,
        plan["team_tokens"],
        plan["model"],
        plan["seed"],
    )
    start = time.monotonic()
    try:
        terminal = run(base.public_task(PANEL, iid), key, model, folder)
        assert terminal["tokens"] == model.used <= plan["team_tokens"]
    finally:
        if folder.exists():
            write(
                folder / "arm.json",
                dict(
                    group=key,
                    seed=plan["seed"],
                    seconds=time.monotonic() - start,
                    logical=model.used,
                ),
            )


def main(op, *args):
    if not os.getuid() or not (DATA / "runs/benchmark-intake-20261130").is_dir():
        raise RuntimeError("Use ordinary account from primary data checkout")
    os.umask(0o077)
    configure(PROFILE, HERE)
    pilot.ROOT = pilot.host.ROOT = DATA
    pilot.RUN = base.RUN
    if op == "freeze":
        return freeze()
    plan = read(PLAN)
    for name, h in plan["files"].items():
        if digest(CODE / name) != h:
            raise ValueError(name)
    for name, h in plan["sdk_files"].items():
        if digest(CACHE / "src/asyncode-sdk" / name) != h:
            raise ValueError(name)
    if op == "launch":
        # vLLM binds a UUID socket in TMPDIR using the literal path, before symlink resolution.
        address = IPC / "local-v353" / "runtime-Q-0" / ("0" * 36)
        if len(os.fsencode(address)) > 107:
            raise ValueError(f"Unix socket path too long: {address}")
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFE)
    if op == "queue":
        (pilot.WORK / "started").touch(exist_ok=False)
        pilot.queue(plan, admission=admission, capacity_check=capacity, lifetime=LIFE - 300)
        write(pilot.WORK / "metrics.json", measure(pilot.WORK, plan))
        return
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong socket path")
        return serve("v353", *args, probe_timeout=60)
    if op == "scorecheck":
        return print(base.scorer().RUN)
    iid, key, slot = args
    if [iid, key] not in plan["jobs"]:
        raise ValueError("outside frozen roster")
    if op == "generate":
        return generate(plan, iid, key, slot)
    if op == "score":
        return base.scorer().score(iid, key, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
