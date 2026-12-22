"""Full trials and subsequent same-state continuations. No cross-run evidence in prompts."""

# ruff: noqa: E402 -- resolve the experimental worktree separately from runtime data.
from pathlib import Path
import os
import sys
import subprocess
import json

HERE = Path(__file__).resolve()
CODE = HERE.parents[2]
DATA = Path.cwd()
sys.path[:0] = [str(HERE.parent), str(CODE / "src"), str(DATA / "tools")]
from prepare_v347 import PANEL, RUN, scorer
from proworksim_coding.flow_runtime import execute, restore
from proworksim_coding.actor import public_task
from proworksim_coding.model import Local
from proworksim_coding.contracts import POLICY
from native_v340 import configure, pilot, read, write, digest
from native_v339 import MODELS
from measure_v344 import measure

PRIMARY = CODE / "artifacts/local-v347"
CONTROLS = PRIMARY / "controls.json"
SDK = CODE / "artifacts/local-v346/sdk-controls.json"
# Each threshold includes ~22 GiB model and workspace + explicit KV + 6 GiB reserve.
TIERS = ((42189, 13312), (38093, 9216), (33280, 4608))
LIFETIME = 7 * 86400


def tier(free):
    return next(((required, kv) for required, kv in TIERS if free >= required), None)


def devices(*, timeout=10):
    raw = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=index,memory.free,memory.total",
            "--format=csv,noheader,nounits",
        ],
        text=True,
        timeout=timeout,
    )
    rows = {}
    for line in raw.splitlines():
        fields = [x.strip() for x in line.split(",")]
        if len(fields) == 3 and all(x.isdecimal() for x in fields):
            i, free, total = map(int, fields)
            if total >= 80000 and tier(free):
                rows[i] = (free, total)
    return rows


def reserved():
    prior = DATA / "runs/local-v345"
    if not prior.is_dir() or (prior / "summary.json").exists():
        return set()
    active = set()
    for line in (prior / "progress.jsonl").read_text().splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e["event"] == "loading":
            active.add(e["card"])
        elif e["event"] == "released":
            active.discard(e["card"])
    return active


def admission(units):
    try:
        rows = devices()
        blocked = reserved() | {u["card"] for u in units.values()}
        return sorted(rows.keys() - blocked, key=lambda c: -rows[c][0])[: max(0, 4 - len(blocked))]
    except (OSError, subprocess.SubprocessError) as exc:
        pilot.log("capacity_probe_unavailable", reason=str(exc)[:150])
        return []


def serve(profile, index, slot, *, probe_timeout=10):
    free, total = devices(timeout=probe_timeout)[int(index)]
    if int(index) in reserved():
        raise RuntimeError("prior queue card")
    required, kv = tier(free - 1024) or tier(free)
    pilot.resources.FRACTIONS[profile] = (required - 6144) / total
    # Import the prepared interpreter from its actual path. Its manifest binds the adapter.
    sys.path.insert(0, str(DATA / "src"))
    from proworksim.software_benchmark_ref_host_v061 import prepare_runtime

    prepare_runtime()
    import serve_local_v318

    pilot.log("cache_profile", slot=int(slot), card=int(index), free_mib=free, kv_mib=kv)
    serve_local_v318.main("Q", index, profile, slot, "shared", kv_bytes=kv * 1024**2)


def freeze(profile, protocol):
    if protocol.exists():
        raise FileExistsError(protocol)
    if profile == "v347":
        controls = read(CONTROLS)
        tasks = [r["instance_id"] for r in controls if r["ok"]]
        assert len(set(tasks)) == len(tasks) == 10 and len({i.split("__")[0] for i in tasks}) == 5
        assert all(
            x["gold"] is True and x["empty"] is False and x["repo"] for x in controls if x["ok"]
        )
        assert all(public_task(PANEL, i)["public_tests"] for i in tasks)
        checks = read(SDK)["controls"]
        assert {c["arm"] for c in checks} == set("SKO") and all(c["finished"] for c in checks)
        dynamic = next(c for c in checks if c["arm"] == "O")
        assert (
            dynamic["osa_saw_integration"]
            and dynamic["registry"]["receipts"]["F1"]["files_in_export"]
        )
        files = [PANEL, CONTROLS, SDK, HERE, *sorted((CODE / "src/proworksim_coding").glob("*.py"))]
        files.extend(
            HERE.with_name(n + ".py")
            for n in (
                "prepare_v347",
                "prepare_v344",
                "native_v339",
                "native_v340",
                "measure_v344",
                "queue_local_v326",
                "serve_local_v318",
                "peer_trial_v326",
                "submission_parser_v320",
                "prepare_v335",
                "score_verified25",
                "verified_test_integrity",
                "score_transport_local_v318",
            )
        )
        jobs = [[iid, a] for i, iid in enumerate(tasks) for a in ("SKO", "KOS", "OSK")[i % 3]]
        plan = dict(
            tasks=tasks,
            jobs=jobs,
            model=MODELS["Q"]["repo"],
            revision=MODELS["Q"]["revision"],
            seed=318,
            dtype="bfloat16",
            thinking=True,
            context=131072,
            worker_output=32768,
            osa_output=6144,
            team_tokens=5000000,
            experience=False,
            cn=False,
            api=False,
            attempts_per_cell=1,
            main=list("SKO"),
            policy=POLICY,
            flow=True,
            max_gpus_including_v345=4,
            cache_tiers_mib=TIERS,
            outcomes=[
                "official code",
                "correct delivery",
                "tokens per correct delivery",
                "active finish",
            ],
            sampling="10 new public tasks, 5 available repositories. No historical task execution in prompts.",
            continuation="First up to four distinct O tasks in panel order with an observed gap, accepted structural change before activation, at least 250000 tokens. No selection on score. No new OSA, remove D7 in both branches.",
            files={str(p.relative_to(CODE)): digest(p) for p in files},
        )
    else:
        parent = read(PRIMARY / "protocol.json")
        pre = DATA / "runs/local-v347"
        if not (pre / "summary.json").exists() or (pre / "PAUSE").exists():
            raise RuntimeError("no completed parent")
        selected = {}
        for iid in parent["tasks"]:
            f = pre / "generation" / "O" / iid / "boundary.json"
            if not f.exists():
                continue
            d = read(f)
            dims = sorted(set(d["decision"]["dims"]) - {"D7"})
            if (
                not dims
                or d["remaining"] < 250000
                or not d["gap"]
                or d["decision"]["action"] != "CHANGE"
            ):
                continue
            restore(d)
            selected[iid] = dict(
                path=str(f.relative_to(DATA)),
                sha256=digest(f),
                dims=dims,
                gap=d["gap"],
                remaining=d["remaining"],
            )
            if len(selected) == 4:
                break
        protocol.parent.mkdir(exist_ok=True)
        if not selected:
            write(protocol.with_name("no-eligible-pairs.json"), {"n": 0})
            return
        jobs = [[iid, a] for iid in selected for a in ("KEEP", "ADAPT")]
        plan = dict(
            parent,
            main=["KEEP", "ADAPT"],
            tasks=list(selected),
            jobs=jobs,
            selected=selected,
            files={
                **parent["files"],
                "artifacts/local-v347/protocol.json": digest(PRIMARY / "protocol.json"),
            },
        )
    write(protocol, plan)
    print("Frozen", profile, len(plan["jobs"]), flush=True)


def generate(profile, plan, iid, arm, slot):
    d = pilot.WORK / "generation" / arm / iid
    task = public_task(PANEL, iid)
    task["repo"] = next(r["repo"] for r in read(CONTROLS) if r["instance_id"] == iid)
    budget = plan["team_tokens"]
    boundary = None
    if profile == "v348":
        spec = plan["selected"][iid]
        f = DATA / spec["path"]
        if digest(f) != spec["sha256"]:
            raise ValueError("checkpoint changed")
        boundary = read(f)
        budget = spec["remaining"]
    model = Local(
        pilot.WORK / f"runtime-Q-{slot}/inference.sock", d, budget, plan["model"], plan["seed"]
    )
    execute(task, arm, model, d, boundary=boundary)


def main(profile, op, *args):
    if profile not in ("v347", "v348") or not os.getuid():
        raise ValueError("invalid runtime")
    os.umask(0o077)
    configure(profile, HERE)
    pilot.ROOT = pilot.host.ROOT = DATA
    pilot.RUN = RUN
    pilot.resources.WORK = DATA / "runs/local-v326r1"
    protocol = CODE / "artifacts" / ("local-" + profile) / "protocol.json"
    if op == "freeze":
        return freeze(profile, protocol)
    plan = read(protocol)
    for path, expected in plan["files"].items():
        if digest(CODE / path) != expected:
            raise ValueError("source changed: " + path)
    if op == "launch":
        return pilot.launch(lifetime=LIFETIME)
    if op == "queue":
        pilot.queue(plan, admission=admission, lifetime=LIFETIME - 300)
        write(pilot.WORK / "metrics.json", measure(pilot.WORK))
        if profile == "v347" and not (pilot.WORK / "PAUSE").exists():
            command = [sys.executable, str(HERE), "v348"]
            subprocess.run([*command, "freeze"], check=True)
            if (CODE / "artifacts/local-v348/protocol.json").exists() and not (
                pilot.WORK / "PAUSE"
            ).exists():
                subprocess.run([*command, "launch"], check=True)
        return
    if op == "serve":
        return serve(profile, *args)
    iid, arm, slot = args
    if [iid, arm] not in plan["jobs"]:
        raise ValueError("not in manifest")
    if op == "score":
        return scorer().score(iid, arm, pilot.LABEL, pilot.LABEL, frozen_panel=PANEL)
    if op == "generate":
        return generate(profile, plan, iid, arm, slot)
    raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
