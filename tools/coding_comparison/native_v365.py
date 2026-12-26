"""v365 dynamic-only online regression with independent worker prompts."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v364 import ART as OLD, r, generate, TASKS  # noqa: E402

ART = OLD.parent / "local-v365"
PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/v65m"
P = r.pilot


JOBS = [[iid, "D"] for iid in TASKS]


def freeze():
    from proworksim_coding import pool

    if PLAN.exists():
        raise FileExistsError(PLAN)
    source = OLD / "protocol.json"
    parent = r.read(source)
    assert [j for j in parent["jobs"] if j[1] == "D"] == JOBS
    controls = OLD.parent / "local-v363/controls.json"
    for path in (r.CODE / parent["panel"], controls):
        assert r.digest(path) == parent["files"][str(path.relative_to(r.CODE))]
    assert set(TASKS) <= {
        c["instance_id"] for c in r.read(controls) if c["ok"] and c["gold"] and not c["empty"]
    }
    sdk = r.read(ART / "sdk.json")
    assert (
        sdk["delivered"]
        and set(sdk["challenge_prompts"]) == set("BCD")
        and set(sdk["worker_prompts"]) == set("ABCD")
    )
    files = {
        *(r.CODE / n for n in parent["files"]),
        source,
        HERE,
        HERE.with_name("native_v364.py"),
        ART / "sdk.json",
        HERE.with_name("check_v365.py"),
        r.CODE / "tests/test_independent_pool_v365.py",
    }
    plan = dict(
        parent,
        profile="v365",
        tasks=list(TASKS),
        jobs=JOBS,
        arms={"D": parent["arms"]["D"]},
        max_cards=3,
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
            independent=pool.INDEPENDENT,
            challenge=pool.CHALLENGE,
            implement=pool.incident_response.IMPLEMENT,
        ),
        primary="D-only correct delivery on the three v364 development issues. Retain every result and all usage. Report official code and delivery separately.",
        reference="Compare with v364 D descriptively. No S or F3 calls, substitutions, retries of runs, or new issues. Original issue and base only. No prior labels, fixes or experience in model context.",
        secondary=[
            "Measure independent guidance on all worker requests and challenge prompts for available candidates.",
            "Trace actual investigations, counted tests, use of peer contributions, and OSA direction changes. Agreement alone does not establish dependence.",
        ],
    )
    assert plan["team_tokens"] == 5000000 and not any(plan[k] for k in ("experience", "cn", "api"))
    r.write(PLAN, plan)
    print(plan["jobs"], plan["seed"], plan["model"])


def main(op, *args):
    if not os.getuid() or not (r.DATA / "runs/benchmark-intake-20261130").is_dir():
        raise ValueError("ordinary data checkout required")
    os.umask(0o077)
    if op == "freeze":
        return freeze()
    plan = r.read(PLAN)
    if plan["jobs"] != JOBS or set(plan["arms"]) != {"D"} or plan["max_cards"] != 3:
        raise ValueError("outside frozen dynamic-only panel")
    r.configure("v365", HERE)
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

        # The v363 paired analysis requires S/F3. There are no in-batch comparators here.
        metrics = summarize(P.WORK, dict(plan, tasks=[]), publish=True)
        metrics.pop("paired")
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
