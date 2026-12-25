"""One matched D-only observation on v361, no new control arms."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v360 import ART as OLD, r  # noqa: E402

ART = OLD.parent / "local-v361"
PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/v61d"
P = r.pilot


def freeze():
    from proworksim_coding import structured, team_review, incident_response, work_product

    if PLAN.exists():
        raise FileExistsError(PLAN)
    source = OLD / "protocol.json"
    parent = r.read(source)
    validation = r.read(ART / "sdk.json")
    if not (
        validation["patch_contract"]
        and validation["integrated"]
        and validation["finished"]
        and validation["model_calls"] == 0
    ):
        raise ValueError("missing product control")
    jobs = [j for j in parent["jobs"] if j == ["sympy__sympy-21612", "D"]]
    if len(jobs) != 1:
        raise ValueError("missing original case")
    config = {
        k: parent[k]
        for k in (
            "model",
            "revision",
            "team_tokens",
            "worker_output",
            "context",
            "dtype",
            "thinking",
            "api",
            "cn",
            "experience",
            "max_cards",
            "sdk_files",
            "delivery_guard",
            "delivery_floor",
            "seed",
            "panel",
        )
    }
    files = {
        *(r.CODE / n for n in parent["files"]),
        HERE,
        source,
        ART / "sdk.json",
        ART / "replay.json",
        HERE.with_name("check_v361.py"),
        HERE.with_name("replay_v361.py"),
        r.CODE / "src/proworksim_coding/work_product.py",
    }
    if any(config[k] for k in ("api", "experience", "cn")) or config["max_cards"] != 5:
        raise ValueError("runtime mismatch")
    config.update(
        profile="v361",
        tasks=[jobs[0][0]],
        product_review=True,
        arms={"D": "OSA with product-based reassignment and duplicate detection"},
        team_review=True,
        incident_response=True,
        jobs=jobs,
        parent=r.digest(source),
        policy=dict(
            osa=work_product.POLICY,
            worker_append=work_product.WORKER,
            products=work_product.PRODUCTS,
            resume=incident_response.RESUME,
            implement=incident_response.IMPLEMENT,
            integrate=incident_response.INTEGRATE,
            owner=team_review.OWNER,
            partner=structured.PARTNER,
            first=structured.FIRST,
            challenge=structured.CHALLENGE,
        ),
        files={str(p.relative_to(r.CODE)): r.digest(p) for p in sorted(files)},
        primary="Nonempty correct delivery on the single SymPy-21612 repeat versus v360 D. Report total input + output including failures; missing scores stay unknown.",
        reference="Historical D only. Same seed and one original issue. No other arm, replacement, or automated resampling. At most two owner session recoveries inside the shared cap.",
    )
    r.write(PLAN, config)
    print(jobs)


def main(op, *args):
    if not os.getuid() or not (r.DATA / "runs/benchmark-intake-20261130").is_dir():
        raise ValueError("ordinary data checkout required")
    os.umask(0o077)
    if op == "freeze":
        return freeze()
    plan = r.read(PLAN)
    if plan["jobs"] != [["sympy__sympy-21612", "D"]]:
        raise ValueError("outside authorized D panel")
    r.configure("v361", HERE)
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
            max_cards=1,
        )
        metrics = r.report(P.WORK, plan, publish=True)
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
    r.generate(plan, iid, arm, slot)


if __name__ == "__main__":
    main(*sys.argv[1:])
