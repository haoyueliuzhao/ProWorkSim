"""v364 three-issue online regression on S, F3 and D with fresh workspaces."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v363 import ART as OLD, r, generate  # noqa: E402

ART = OLD.parent / "local-v364"
PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/v64m"
P = r.pilot


TASKS = ("sympy__sympy-15875", "sympy__sympy-15599", "django__django-11815")


def freeze():
    from proworksim_coding import pool

    if PLAN.exists():
        raise FileExistsError(PLAN)
    source = OLD / "protocol.json"
    parent = r.read(source)
    controls = r.read(OLD / "controls.json")
    if not set(TASKS) <= {
        x["instance_id"] for x in controls if x["ok"] and x["gold"] is True and x["empty"] is False
    }:
        raise ValueError("Missing matched controls")
    for p in [OLD / "controls.json", OLD / "panel.json"]:
        if r.digest(p) != parent["files"][str(p.relative_to(r.CODE))]:
            raise ValueError(p)
    sdk = r.read(ART / "sdk.json")
    assert all(sdk[k]["finished"] for k in ("D", "S", "F3"))
    assert (
        len(sdk["D"]["restored"]) == 4 and r.read(ART / "replay.json")["expectations_tested"] == 29
    )
    files = {
        *(r.CODE / n for n in parent["files"]),
        source,
        HERE,
        HERE.with_name("native_v363.py"),
        ART / "sdk.json",
        ART / "replay.json",
        *(r.CODE / "src/proworksim_coding").glob("*.py"),
        HERE.with_name("check_v364.py"),
        HERE.with_name("replay_v364.py"),
        r.CODE / "tests/test_pool_feedback.py",
    }
    plan = dict(
        parent,
        profile="v364",
        tasks=list(TASKS),
        jobs=[job for job in parent["jobs"] if job[0] in TASKS],
        parent=r.digest(source),
        files={str(p.relative_to(r.CODE)): r.digest(p) for p in sorted(files)},
        policy=dict(
            osa=pool.POLICY,
            first=pool.FIRST,
            peer=pool.PEER,
            owner=pool.OWNER,
            report=pool.RETURN,
            questions=pool.QUESTIONS,
            products=pool.work_product.PRODUCTS,
            independent=pool.work_product.INDEPENDENT,
            implement=pool.incident_response.IMPLEMENT,
        ),
        reference="Only the three prior S wins against D. Fresh checkout, one generation per arm, prior order and seed. Historical regrades excluded. No resampling, no generalization claim.",
        secondary=[
            "Distinguish counted checks and failed probes. Compare earlier versions and actual claims.",
            "Check version delivery, import, testing, and use separately. Inspect repeated searches and invalid targets.",
            "Check whether answer text enters assignments and whether routing resets investigation progress.",
        ],
    )
    assert (
        plan["team_tokens"] == 5000000
        and plan["max_cards"] == 5
        and not any(plan[k] for k in ("experience", "cn", "api"))
    )
    r.write(PLAN, plan)
    print(plan["jobs"], plan["seed"], plan["model"])


def main(op, *args):
    if not os.getuid() or not (r.DATA / "runs/benchmark-intake-20261130").is_dir():
        raise ValueError("ordinary data checkout required")
    os.umask(0o077)
    if op == "freeze":
        return freeze()
    plan = r.read(PLAN)
    if (
        tuple(plan["tasks"]) != TASKS
        or len(plan["jobs"]) != 9
        or set(map(tuple, plan["jobs"]))
        != {(iid, k) for iid in plan["tasks"] for k in ("S", "F3", "D")}
    ):
        raise ValueError("outside authorized panel")
    r.configure("v364", HERE)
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
