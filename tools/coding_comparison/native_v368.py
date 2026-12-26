"""Frozen six-task native Qwen S/F3/D0/D2 pilot."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v367 import ART as OLD, r  # noqa: E402

ART = OLD.parent / "local-v368"
PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/v68m"
P = r.pilot


def freeze():
    from proworksim_coding import pool
    import random

    if PLAN.exists():
        raise FileExistsError(PLAN)
    source = OLD / "protocol.json"
    parent = r.read(source)
    from proworksim_coding import closure

    panel = r.read(ART / "panel.json")
    controls = r.read(ART / "controls.json")
    tasks = [
        x["instance_id"] for x in controls if x["ok"] and x["gold"] is True and x["empty"] is False
    ]
    assert len(set(tasks)) == len(tasks) == 6
    assert tasks == [x["instance_id"] for x in panel["rows"]]
    assert sorted(map(len, panel["strata"].values())) == [2, 2, 2]
    reserve = r.read(ART.parent / "local-v355-design/panel.json")["reserve"]
    retired = panel["released_from_v355"]
    remaining = [x for x in reserve if x["instance_id"] not in tasks]
    assert len(remaining) == 36 and set(retired) == set(tasks) & {x["instance_id"] for x in reserve}
    r.write(
        ART / "confirmation-remaining.json",
        dict(
            source="v355",
            retired=retired,
            remaining=remaining,
            note="Candidates only. Check all later exclusions again before confirmation.",
        ),
    )
    for case in ("D0", "D2", "F3", "cache", "blank", "decline"):
        sdk = r.read(ART / f"sdk-{case}.json")
        assert sdk["scripted"] and sdk["status"] == (
            "DELIVERY_BLOCKED" if case == "decline" else "DELIVERED"
        )
    assert len(r.read(ART / "replay.json")["controls"]) == 5
    files = {
        *(r.CODE / n for n in parent["files"]),
        HERE,
        source,
        *ART.glob("*.json"),
        *(r.CODE / "src/proworksim_coding").glob("*.py"),
        *HERE.parent.glob("*_v368.py"),
        *(
            HERE.with_name(n + ".py")
            for n in ("native_v367", "check_inbox_v367r1", "audit_stage_delivery", "measure_v363")
        ),
        r.CODE / "tests/test_v368.py",
    }
    groups = {
        "S": "Native OpenHands owner alone",
        "F3": "Fixed owner + independent diagnosis and alternative",
        "D0": "Role guidance with common implementation and recovery fixes, 1-4 workers",
        "D2": "Same OSA and tools as D0 with a single objective and scoped evidence view",
    }
    jobs = []
    seeds = [36801, 36802]
    for seed in seeds:
        rng = random.Random(seed)
        ordered = tasks.copy()
        rng.shuffle(ordered)
        for iid in ordered:
            order = list(groups)
            rng.shuffle(order)
            jobs.extend([[iid, f"{k}-{seed}"] for k in order])
    config = dict(parent)
    config.pop("seed")
    config.update(
        profile="v368",
        max_cards=5,
        seeds=seeds,
        tasks=tasks,
        panel="artifacts/local-v368/panel.json",
        groups=groups,
        arms={f"{k}-{seed}": desc for seed in seeds for k, desc in groups.items()},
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
            independent=pool.INDEPENDENT,
            phases=closure.GOALS,
            roles=closure.ROLES,
            final=closure.FINAL,
            challenge=pool.CHALLENGE,
            questions=pool.QUESTIONS,
            job_outputs=pool.JOBS,
            focus=pool.OWNER_FOCUS,
            implement=pool.incident_response.IMPLEMENT,
        ),
        files={str(p.relative_to(r.CODE)): r.digest(p) for p in sorted(files)},
        primary="Correct delivery = accepted nonempty finish and official pass. D2 vs D0, then D2 vs S and D2 vs F3 on same issue and seed. Report code, delivery, all input + output, failures, peak roster, individual transfers. Unknown is separate.",
        reference="Two matched seeds per issue per arm. Random dispatch order within tasks. No substitution or automatic resampling. Passive logs only. Do not infer marginal causality from self-selected team sizes.",
    )
    config["secondary"] = [
        "First actual source edit, transition after receipt, no-product alarms, refusal vs submission",
        "Final request coverage by phase",
        "Independent incremental evidence and version-valid tests",
        "Owner receipt, use, same-input retest and outcome separately. No credit from mere report counts.",
    ]
    assert config["team_tokens"] == 5_000_000 and not any(
        config[k] for k in ("experience", "cn", "api")
    )
    r.write(PLAN, config)
    print(jobs)


def generate(plan, iid, arm, slot):
    from proworksim_coding.pool import run
    import time

    d = P.WORK / "generation" / arm / iid
    group, seed = arm.split("-")
    model = r.Local(
        P.WORK / f"runtime-Q-{slot}/inference.sock",
        d,
        plan["team_tokens"],
        plan["model"],
        int(seed),
    )
    model.delivery_guard = True
    start = time.monotonic()
    try:
        public = r.base.public_task(r.CODE / plan["panel"], iid)
        term = run(public, group, model, d)
        assert term["tokens"] == model.used <= plan["team_tokens"]
    finally:
        if d.is_dir():
            r.write(
                d / "arm.json",
                dict(
                    group=group,
                    seed=int(seed),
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
    if len(plan["jobs"]) != 48 or set(map(tuple, plan["jobs"])) != {
        (iid, f"{k}-{seed}")
        for iid in plan["tasks"]
        for k in ("S", "F3", "D0", "D2")
        for seed in (36801, 36802)
    }:
        raise ValueError("outside authorized panel")
    r.configure("v368", HERE)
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
        from measure_v368 import publish

        publish(P.WORK, plan, r.CODE)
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
