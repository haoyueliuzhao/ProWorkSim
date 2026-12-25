"""Frozen eight-task native Qwen S/F3/D pilot."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v362 import ART as OLD, r  # noqa: E402

ART = OLD.parent / "local-v363"
PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/v63m"
P = r.pilot


def freeze():
    from proworksim_coding import pool
    import random

    if PLAN.exists():
        raise FileExistsError(PLAN)
    source = OLD / "protocol.json"
    parent = r.read(source)
    controls = r.read(ART / "controls.json")
    tasks = [
        x["instance_id"] for x in controls if x["ok"] and x["gold"] is True and x["empty"] is False
    ]
    assert len(set(tasks)) == len(tasks) == 8
    assert tasks == [
        x["instance_id"] for x in r.read(ART / "panel.json")["rows"] if x["stratum"] == "primary"
    ]
    sdk = r.read(ART / "sdk.json")["controls"]
    assert sdk["D"]["restored_members"] == 4 and all(sdk[k]["delivered"] for k in ("S", "F3", "D"))
    assert len(r.read(ART / "replay.json")["missing_pytest"]) == 3
    files = {
        *(r.CODE / n for n in parent["files"]),
        HERE,
        source,
        *(ART / n for n in ("sdk.json", "panel.json", "controls.json", "replay.json")),
        *(r.CODE / "src/proworksim_coding").glob("*.py"),
        *HERE.parent.glob("*_v363.py"),
        r.CODE / "tests/test_pool.py",
    }
    groups = {
        "S": "Native OpenHands owner alone",
        "F3": "Fixed owner + independent diagnosis and alternative",
        "D": "OSA allocation from A up to four isolated workers",
    }
    jobs = []
    rng = random.Random(36301)
    for iid in tasks:
        order = list(groups)
        rng.shuffle(order)
        jobs.extend([[iid, k] for k in order])
    config = dict(parent)
    config.update(
        profile="v363",
        max_cards=5,
        seed=36301,
        tasks=tasks,
        panel="artifacts/local-v363/panel.json",
        arms=groups,
        jobs=jobs,
        product_review=False,
        parent=r.digest(source),
        policy=dict(
            osa=pool.POLICY,
            owner=pool.OWNER,
            first=pool.FIRST,
            peer=pool.PEER,
            report=pool.RETURN,
            products=pool.PRODUCTS,
            independent=pool.work_product.INDEPENDENT,
            implement=pool.incident_response.IMPLEMENT,
        ),
        files={str(p.relative_to(r.CODE)): r.digest(p) for p in sorted(files)},
        primary="Correct delivery = accepted nonempty finish and official pass. D vs S and D vs F3 on same issue. Report code, delivery, all input + output, failures, peak roster, individual transfers. Unknown is separate.",
        reference="One seed per arm. Random dispatch order within tasks. No substitution or automatic resampling. Passive logs only. Do not infer marginal causality from self-selected team sizes.",
    )
    r.write(PLAN, config)
    print(jobs)


def generate(plan, iid, arm, slot):
    from proworksim_coding.pool import run
    import time

    d = P.WORK / "generation" / arm / iid
    model = r.Local(
        P.WORK / f"runtime-Q-{slot}/inference.sock",
        d,
        plan["team_tokens"],
        plan["model"],
        plan["seed"],
    )
    model.delivery_guard = True
    start = time.monotonic()
    try:
        public = r.base.public_task(r.CODE / plan["panel"], iid)
        term = run(public, arm, model, d)
        assert term["tokens"] == model.used <= plan["team_tokens"]
    finally:
        if d.is_dir():
            r.write(
                d / "arm.json",
                dict(
                    group=arm,
                    seed=plan["seed"],
                    seconds=time.monotonic() - start,
                    logical=model.used,
                ),
            )


def main(op, *args):
    if not os.getuid() or not (r.DATA / "runs/benchmark-intake-20261130").is_dir():
        raise ValueError("ordinary data checkout required")
    os.umask(0o077)
    if op == "freeze":
        return freeze()
    plan = r.read(PLAN)
    if len(plan["jobs"]) != 24 or set(map(tuple, plan["jobs"])) != {
        (iid, k) for iid in plan["tasks"] for k in ("S", "F3", "D")
    }:
        raise ValueError("outside authorized panel")
    r.configure("v363", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    for root, files in ((r.CODE, plan["files"]), (r.CACHE / "src/asyncode-sdk", plan["sdk_files"])):
        for name, h in files.items():
            if r.digest(root / name) != h:
                raise ValueError(name)
    if op == "launch":
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(P.WORK, target_is_directory=True)
        return P.launch(lifetime=r.LIFE)
    if op == "serve":
        P.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != P.WORK.resolve():
            raise RuntimeError("wrong socket")
        return r.serve("v353", *args, probe_timeout=60)
    if op == "queue":
        (P.WORK / "started").touch(exist_ok=False)
        P.queue(
            plan,
            admission=r.admit,
            capacity_check=r.capacity,
            lifetime=r.LIFE - 300,
            max_cards=plan["max_cards"],
        )
        from measure_v363 import summarize

        metrics = summarize(P.WORK, plan, publish=True)
        r.write(P.WORK / "metrics.json", metrics)
        return
    if op == "scorecheck":
        return print(r.scorer().RUN)
    iid, arm, slot = args
    if [iid, arm] not in plan["jobs"]:
        raise ValueError("outside manifest")
    if op == "score":
        return r.scorer().score(iid, arm, P.LABEL, P.LABEL, frozen_panel=r.CODE / plan["panel"])
    if op != "generate":
        raise ValueError(op)
    if Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    generate(plan, iid, arm, slot)


if __name__ == "__main__":
    main(*sys.argv[1:])
