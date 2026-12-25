"""One matched D-only observation on v362, no new control arms."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v361 import ART as OLD, r  # noqa: E402

ART = OLD.parent / "local-v362"
PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/v62d"
P = r.pilot


def freeze():
    from proworksim_coding import structured, team_review, incident_response, work_product

    if PLAN.exists():
        raise FileExistsError(PLAN)
    source = OLD / "protocol.json"
    parent = r.read(source)
    validation = r.read(ART / "sdk.json")
    if validation["model_calls"] or not all(
        validation[key]
        for key in ("osa_received", "owner_received", "issue_only_alternative", "owner_finished")
    ):
        raise ValueError("missing isolated task control")
    if parent["jobs"] != [["sympy__sympy-21612", "D"]] or any(
        parent[k] for k in ("api", "cn", "experience")
    ):
        raise ValueError("unexpected task or runtime")
    files = {
        *(r.CODE / n for n in parent["files"]),
        HERE,
        source,
        ART / "sdk.json",
        ART / "replay.json",
        HERE.with_name("check_v362.py"),
        HERE.with_name("replay_v362.py"),
    }
    config = dict(parent)
    config.update(
        profile="v362",
        max_cards=1,
        arms={
            "D": "Dynamic OSA with setup error feedback, intent checks and independent alternatives"
        },
        parent=r.digest(source),
        policy=dict(
            osa=work_product.POLICY,
            worker_append=work_product.WORKER,
            products=work_product.PRODUCTS,
            independent=work_product.INDEPENDENT,
            resume=incident_response.RESUME,
            implement=incident_response.IMPLEMENT,
            integrate=incident_response.INTEGRATE,
            owner=team_review.OWNER,
            partner=structured.PARTNER,
            first=structured.FIRST,
            challenge=structured.CHALLENGE,
        ),
        files={str(p.relative_to(r.CODE)): r.digest(p) for p in sorted(files)},
        primary="Nonempty correct delivery on the single SymPy-21612 repeat versus v361 D. Report total input + output including failures; missing scores stay unknown.",
        reference="Historical D only. Same seed and one original issue. No other arm, replacement, or automated resampling. At most two owner session recoveries inside the shared cap.",
    )
    r.write(PLAN, config)
    print(config["jobs"])


def main(op, *args):
    if not os.getuid() or not (r.DATA / "runs/benchmark-intake-20261130").is_dir():
        raise ValueError("ordinary data checkout required")
    os.umask(0o077)
    if op == "freeze":
        return freeze()
    plan = r.read(PLAN)
    if plan["jobs"] != [["sympy__sympy-21612", "D"]]:
        raise ValueError("outside authorized D panel")
    r.configure("v362", HERE)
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
