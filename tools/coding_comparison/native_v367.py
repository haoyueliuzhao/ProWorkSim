"""Frozen six-task native Qwen S/F3/D0/D1 pilot."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v366 import ART as OLD, r, generate  # noqa: E402

ART = OLD.parent / "local-v367"
PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/v67m"
P = r.pilot


def freeze():
    from proworksim_coding import pool
    import random

    if PLAN.exists():
        raise FileExistsError(PLAN)
    source = OLD / "protocol.json"
    parent = r.read(source)
    for name in ("panel.json", "controls.json"):
        path = OLD / name
        assert r.digest(path) == parent["files"][str(path.relative_to(r.CODE))]
    controls = r.read(OLD / "controls.json")
    tasks = [
        x["instance_id"] for x in controls if x["ok"] and x["gold"] is True and x["empty"] is False
    ]
    assert len(set(tasks)) == len(tasks) == 6
    assert tasks == [
        x["instance_id"] for x in r.read(OLD / "panel.json")["rows"] if x["stratum"] == "primary"
    ]
    sdk = r.read(ART / "sdk.json")
    assert all(sdk[k]["delivered"] and sdk[k]["scripted"] for k in ("S", "F3", "D0", "D1"))
    for arm in ("D0", "D1"):
        assert "B" in sdk[arm]["review"] and sdk[arm]["private"] == list("BCD")
    assert sdk["decline"] == "DELIVERY_BLOCKED"
    replay = r.read(ART / "replay.json")
    assert len(replay["owner_alerts"]) == 3 and replay["piped_test"]["status"] == "runner_error"
    files = {
        *(r.CODE / n for n in parent["files"]),
        HERE,
        source,
        *(ART / n for n in ("sdk.json", "replay.json")),
        *(r.CODE / "src/proworksim_coding").glob("*.py"),
        *HERE.parent.glob("*_v367.py"),
        r.CODE / "tests/test_stage_prompt.py",
        HERE.with_name("native_v366.py"),
        r.CODE / "tests/test_v367.py",
    }
    groups = {
        "S": "Native OpenHands owner alone",
        "F3": "Fixed owner + independent diagnosis and alternative",
        "D0": "Role guidance with common implementation and recovery fixes, 1-4 workers",
        "D1": "Same OSA, execution and visibility as D0 with stage-specific worker prompts",
    }
    jobs = []
    rng = random.Random(36601)
    for iid in tasks:
        order = list(groups)
        rng.shuffle(order)
        jobs.extend([[iid, k] for k in order])
    from proworksim_coding import stage_prompt

    assert jobs == parent["jobs"] and tasks == parent["tasks"]
    config = dict(parent)
    config.update(
        profile="v367",
        max_cards=5,
        seed=36601,
        tasks=tasks,
        panel=parent["panel"],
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
            independent=pool.INDEPENDENT,
            phases=stage_prompt.STAGES,
            blocked=stage_prompt.BLOCKED,
            challenge=pool.CHALLENGE,
            questions=pool.QUESTIONS,
            job_outputs=pool.JOBS,
            focus=pool.OWNER_FOCUS,
            implement=pool.incident_response.IMPLEMENT,
        ),
        files={str(p.relative_to(r.CODE)): r.digest(p) for p in sorted(files)},
        primary="Correct delivery = accepted nonempty finish and official pass. D1 vs D0, then D1 vs S and D1 vs F3 on same issue. Report code, delivery, all input + output, failures, peak roster, individual transfers. Unknown is separate.",
        reference="One seed per arm. Random dispatch order within tasks. No substitution or automatic resampling. Passive logs only. Do not infer marginal causality from self-selected team sizes.",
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


def available(units):
    # v366 has dispatched its full panel and can only release cards.
    busy = r.active_parent_cards(r.DATA / "runs/local-v366", "v366")
    capacity = max(0, 5 - len(units) - len(busy))
    return [i for i in r.admit(units) if i not in busy][:capacity]


def main(op, *args):
    if not os.getuid() or not (r.DATA / "runs/benchmark-intake-20261130").is_dir():
        raise ValueError("ordinary data checkout required")
    os.umask(0o077)
    if op == "freeze":
        return freeze()
    plan = r.read(PLAN)
    if len(plan["jobs"]) != 24 or set(map(tuple, plan["jobs"])) != {
        (iid, k) for iid in plan["tasks"] for k in ("S", "F3", "D0", "D1")
    }:
        raise ValueError("outside authorized panel")
    r.configure("v367", HERE)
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
            admission=available,
            capacity_check=r.capacity,
            lifetime=r.LIFE - 300,
            max_cards=plan["max_cards"],
        )
        from measure_v363 import summarize

        metrics = summarize(P.WORK, dict(plan, tasks=[]), publish=True)
        metrics["paired"] = {}
        by = {(row["instance"], row["arm"]): row["success"] for row in metrics["rows"]}
        from collections import Counter

        for other in ("D0", "S", "F3"):
            counts = Counter()
            for iid in plan["tasks"]:
                a, b = by[iid, "D1"], by[iid, other]
                counts[
                    "unknown" if None in (a, b) else "win" if a > b else "loss" if a < b else "tie"
                ] += 1
            metrics["paired"]["D1_vs_" + other] = counts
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
