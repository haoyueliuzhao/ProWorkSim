"""Matched live rerun of the v369 panel under the v370 evidence and handoff policy."""

import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v369 import ART as OLD, P, generate, r  # noqa: E402

ART = OLD.parent / "local-v370"
PLAN = ART / "protocol.json"
IPC = r.DATA / "runs/v70m"


def freeze():
    from proworksim_coding import pool, closure

    if PLAN.exists():
        raise FileExistsError(PLAN)
    parent = OLD / "protocol.json"
    plan = r.read(parent)
    assert plan["profile"] == "v369" and len(plan["tasks"]) == 6
    assert plan["max_cards"] == 5 and plan["team_tokens"] == 5_000_000
    assert plan["thinking"] and not any(plan[k] for k in ("api", "experience", "cn"))
    for name in (plan["panel"], "artifacts/local-v368/controls.json"):
        assert r.digest(r.CODE / name) == plan["files"][name]
    replay = r.read(ART / "replay.json")
    assert (
        replay["unreturned"]["work"] == 18
        and replay["all_d2"]["return_offers"] == replay["all_d2"]["works_offered"]
    )
    sdk = r.read(ART / "sdk.json")
    assert (
        sdk["owner_received"] and sdk["cleared"] and sdk["handoff"] and sdk["handback_goals"] == 1
    )
    files = {
        *(r.CODE / name for name in plan["files"]),
        parent,
        HERE.with_name("native_v369.py"),
        HERE,
        *HERE.parent.glob("*_v370.py"),
        *ART.glob("*.json"),
        *(r.CODE / "src/proworksim_coding").glob("*.py"),
        r.CODE / "tests/test_v370.py",
    }
    plan.update(
        profile="v370",
        parent=r.digest(parent),
        files={str(p.relative_to(r.CODE)): r.digest(p) for p in sorted(files)},
    )
    plan["policy"].update(
        osa=pool.POLICY,
        owner=pool.OWNER,
        first=pool.FIRST,
        peer=pool.PEER,
        report=pool.RETURN,
        phases=closure.GOALS,
        roles=closure.ROLES,
        final=closure.FINAL,
    )
    plan["secondary"] = [
        "Measure v370 against v369 within issue, seed and arm on confirmed delivery, code and total usage. Preserve unknowns.",
        "Report return opportunities, actual subsequent reports to A, presentation, associated checks and unresolved assignment outcomes separately.",
        "Inspect review_gap and repeated_input decision windows and subsequent assignment changes. Do not infer causal impact from timing.",
        "Track owner failure reassessment and candidate version, including actual checks after repair.",
    ]
    r.write(PLAN, plan)
    print(len(plan["jobs"]), plan["profile"], plan["seeds"], r.digest(PLAN))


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
    r.configure("v370", HERE)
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
