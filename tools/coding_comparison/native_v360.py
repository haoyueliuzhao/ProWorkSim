"""One matched D-only observation on v360, no new control arms."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v359 import ART as OLD, r  # noqa: E402

ART = OLD.parent / "local-v360"
PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/v60d"
P = r.pilot


def freeze():
    from proworksim_coding import structured, team_review, incident_response

    if PLAN.exists():
        raise FileExistsError(PLAN)
    source = OLD / "protocol.json"
    parent = r.read(source)
    validation = r.read(ART / "sdk.json")
    if not all(
        validation[k]
        for k in (
            "sdk_stall_recovered",
            "conflicting_choice_corrected",
            "partner_patch_integrated",
            "dependency_extracted",
            "finished",
        )
    ):
        raise ValueError("missing recovery control")
    jobs = [j for j in parent["jobs"] if j[1] == "D"]
    if len(jobs) != 4 or set(t for t, a in jobs) != set(parent["tasks"]):
        raise ValueError("panel drift")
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
            "tasks",
        )
    }
    files = {
        *(r.CODE / n for n in parent["files"]),
        HERE,
        source,
        ART / "sdk.json",
        ART / "replay.json",
        HERE.with_name("check_v360.py"),
        HERE.with_name("replay_v360.py"),
        r.CODE / "src/proworksim_coding/incident_response.py",
    }
    if any(config[k] for k in ("api", "experience", "cn")) or config["max_cards"] != 5:
        raise ValueError("runtime mismatch")
    config.update(
        profile="v360",
        arms={"D": "OSA with team incident response and bounded in-session recovery"},
        team_review=True,
        incident_response=True,
        jobs=jobs,
        parent=r.digest(source),
        policy=dict(
            osa=structured.SYSTEM + "\n" + team_review.POLICY + "\n" + incident_response.POLICY,
            resume=incident_response.RESUME,
            implement=incident_response.IMPLEMENT,
            integrate=incident_response.INTEGRATE,
            owner=team_review.OWNER,
            partner=structured.PARTNER,
            first=structured.FIRST,
            challenge=structured.CHALLENGE,
        ),
        files={str(p.relative_to(r.CODE)): r.digest(p) for p in sorted(files)},
        primary="Correct deliveries out of four and paired delta versus v359 D. Report total input + output including failures; missing scores stay unknown.",
        reference="Historical D only. Same seed and four issues. No other arm, replacement, or automated resampling. At most two owner session recoveries inside the shared cap.",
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
    if len(plan["jobs"]) != 4 or any(a != "D" for _, a in plan["jobs"]):
        raise ValueError("outside authorized D panel")
    r.configure("v360", HERE)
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
            max_cards=r.MAX_CARDS,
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
