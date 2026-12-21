"""Matched strong single, G01 and two independent half-budget searches."""

# ruff: noqa: E402
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import os
import time

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src"), str(ROOT / "tools")]
from native_v355 import (
    pilot,
    base,
    admission,
    shared,
    serve,
    configure,
    digest,
    write,
    read,
    Local,
    execute,
    TIERS,
    MODELS,
    LIFETIME,
    PANEL,
    VERSION,
)
from proworksim_coding.actor import CACHE
from proworksim_coding.native_single import run_single
from proworksim_coding.reliability import TURN
from design_v355 import selection

PROFILE = "v356"
ART = ROOT / "artifacts/local-v356"
PLAN = ART / "protocol.json"
IPC = ROOT / "runs/v6"
SEEDS = (356, 357)


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    sdk = read(ART / "sdk.json")
    assert sdk["native_agent"] and sdk["checkout_preserved"] and sdk["team_received"]
    old = read(PANEL.parent / "protocol.json")
    tasks = old["tasks"]
    panel = read(PANEL)
    assert len(set(tasks)) == len(tasks) == 12 and tasks == [
        c["instance_id"] for c in panel["controls"]
    ]
    for c in panel["controls"]:
        assert c["ok"] and c["gold"] is True and c["empty"] is False and c["repo"]
        assert base.public_task(PANEL, c["instance_id"])["public_tests"]
    design = read(ART.parent / "local-v355-design/panel.json")
    available, ids = selection(design["historical"], return_unused=True)
    eligible = {i for v in available.values() for i in v}
    held = [r["instance_id"] for r in design["reserve"]]
    assert len(set(held)) == len(held) == 40 and not set(held) & set(tasks)
    assert all(ids[r["instance_id"]] == r["index"] for r in design["reserve"])
    devbases = {
        read(Path(r["configuration"]["path"]))["public_task"]["base_commit"] for r in panel["rows"]
    }
    checks = []
    for r in design["reserve"]:
        key = r["instance_id"]
        # Only inspect public version metadata. Never load patches or evaluator tests here.
        pub = read(
            ROOT / f"runs/software-benchmark-v064/full-verified-r1/configs/{r['index']}.json"
        )["public_task"]
        checks.append(
            dict(
                task=key,
                history_hit=key not in eligible,
                shared_dev_base=pub["base_commit"] in devbases,
                base=pub["base_commit"],
            )
        )
    write(
        ART / "reserve.json",
        dict(
            scope="ID history and public revisions only; no holdout controls or inference",
            rows=checks,
        ),
    )
    arms = {}
    jobs = []
    # Balance which method starts first and spread the repository mix across slots.
    for k, seed in enumerate(SEEDS):
        for group in ("S0", "M0", "P2"):
            arms[f"{group}_{seed}"] = dict(
                group=group, seed=seed, replicas=2 if group == "P2" else 1
            )
        for phase in range(2):
            for j, t in enumerate(tasks):
                jobs.append([t, ("S0", "M0")[(phase + j + k) % 2] + "_" + str(seed)])
        jobs.extend([t, f"P2_{seed}"] for t in tasks[:8])
    assert len(set(map(tuple, jobs))) == len(jobs) == 64
    files = {ROOT / name for name in old["files"]}
    files.update(
        [
            HERE,
            ROOT / "src/proworksim_coding/native_single.py",
            PANEL.parent / "protocol.json",
            ART / "sdk.json",
            ART / "reserve.json",
            HERE.with_name("native_v355.py"),
            HERE.with_name("check_v356_sdk.py"),
            HERE.with_name("measure_v356.py"),
            HERE.with_name("design_v355.py"),
            HERE.with_name("audit_v353_final.py"),
        ]
    )
    sdk_dir = CACHE / "src/asyncode-sdk"
    native_hashes = {
        str(p.relative_to(sdk_dir)): digest(p)
        for p in [
            sdk_dir / "openhands-sdk/openhands/sdk/agent/agent.py",
            sdk_dir / "openhands-sdk/openhands/sdk/conversation/impl/local_conversation.py",
            sdk_dir / "openhands-tools/openhands/tools/preset/default.py",
        ]
    }
    plan = dict(
        tasks=tasks,
        sdk_files=native_hashes,
        arms=arms,
        jobs=jobs,
        id_orders=old["id_orders"],
        seeds=SEEDS,
        model=MODELS["Q"]["repo"],
        revision=MODELS["Q"]["revision"],
        thinking=True,
        dtype="bfloat16",
        worker_version="v356.0",
        osa_version=VERSION,
        context=131072,
        worker_output=32768,
        osa_output=6144,
        experience=False,
        cn=False,
        api=False,
        team_tokens=5000000,
        attempts_per_cell=1,
        max_cards=4,
        cache_tiers_mib=TIERS,
        solo="OpenHands SDK Agent + Conversation.run, original issue, native offline tools and default condenser. No OSA, team overlay, forced reset or extra messages.",
        m0_owner_review_turns=2,
        turn_allowance=TURN,
        main="S0 independent single vs M0 G01 from a fresh opening for every seed. Two seeds nested in each of 12 development issues.",
        independent="P2 uses two concurrent S0 searches, seed and seed+1000, 2500000 tokens each. Prefer nonempty, then explicit delivery; tie to first. Only one locked export graded. No selection on interruption.",
        outcomes="Code, explicit delivery and intersection separately. Cost includes both searches, failures, opening, summary and all OSA requests. Unknown scores stay unknown.",
        files={str(p.relative_to(ROOT)): digest(p) for p in sorted(files)},
    )
    write(PLAN, plan)
    print("frozen", len(jobs), "cells; reserved ID overlaps", sum(c["history_hit"] for c in checks))


def pick(outcomes):
    """Uses no grade, test outcome or language-model judge."""
    if len(outcomes) != 2:
        raise ValueError("incomplete independent searches")
    return max(range(2), key=lambda j: (outcomes[j]["nonempty"], outcomes[j]["finished"], -j))


def generate(plan, iid, arm, slot):
    folder = pilot.WORK / "generation" / arm / iid
    spec = plan["arms"][arm]
    seed = spec["seed"]
    task = base.public_task(PANEL, iid)
    task.update(
        adaptive=True,
        reliable=True,
        contract_v354=True,
        trial356=True,
        opening_id_order=plan["id_orders"][iid],
        repo=next(x["repo"] for x in read(PANEL)["controls"] if x["instance_id"] == iid),
    )
    sock = pilot.WORK / f"runtime-Q-{slot}/inference.sock"
    started = time.monotonic()

    def one(index):
        path = folder if spec["replicas"] == 1 else folder / f"search-{index}"
        model = Local(
            sock, path, plan["team_tokens"] // spec["replicas"], plan["model"], seed + index * 1000
        )
        model.transport_profile = "v356.0"
        model.fit_history = spec["group"] == "M0"
        point, meta = None, {}
        if spec["group"] == "M0":
            point, meta = shared(task, seed, model, pilot.WORK / "opening" / str(seed) / iid)
            result, _ = execute(task, "G01", model, path, boundary=point)
        else:
            result = run_single(task, model, path)
        assert result["tokens"] == model.used <= model.budget
        return dict(
            seed=model.seed,
            opening=meta,
            logical=model.used,
            finished=result["finished"],
            nonempty=bool(read(path / "prediction.json")["model_patch"].strip()),
        )

    if spec["replicas"] == 2:
        folder.mkdir(parents=True, exist_ok=False)
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(one, range(2)))
        chosen = pick(outcomes)
        write(folder / "selection.json", dict(searches=outcomes, chosen=chosen))
        search = folder / f"search-{chosen}"
        write(folder / "prediction.json", read(search / "prediction.json"))
        result = read(search / "terminal.json")
        result.update(selected_tokens=result["tokens"], tokens=sum(x["logical"] for x in outcomes))
        write(folder / "terminal.json", result)
    else:
        outcomes = [one(0)]
    write(
        folder / "arm.json",
        dict(
            seed=seed,
            seconds=time.monotonic() - started,
            searches=outcomes,
            logical=sum(x["logical"] for x in outcomes),
            opening=outcomes[0]["opening"],
        ),
    )


def main(op, *args):
    if not os.getuid():
        raise PermissionError()
    os.umask(0o077)
    configure(PROFILE, HERE)
    pilot.RUN = base.RUN
    if op == "freeze":
        return freeze()
    plan = read(PLAN)
    for name, h in plan["sdk_files"].items():
        if digest(CACHE / "src/asyncode-sdk" / name) != h:
            raise ValueError(name)
    for name, h in plan["files"].items():
        if digest(ROOT / name) != h:
            raise ValueError(name)
    if op == "launch":
        IPC.mkdir()
        (IPC / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFETIME)
    if op == "serve":
        pilot.resources.WORK = IPC / "local-v326r1"
        if (IPC / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong socket directory")
        return serve("v353", *args)
    if op == "queue":
        with (pilot.WORK / "started").open("x"):
            pilot.queue(plan, admission=admission, lifetime=LIFETIME - 300)
        from measure_v356 import measure

        return write(pilot.WORK / "metrics.json", measure(pilot.WORK, plan))
    iid, arm, slot = args
    if [iid, arm] not in plan["jobs"]:
        raise ValueError("unregistered cell")
    if op == "generate":
        return generate(plan, iid, arm, slot)
    if op == "score":
        return base.scorer().score(iid, arm, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
