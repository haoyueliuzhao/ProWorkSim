"""Single-attempt recovery for interrupted G01 cells. Fork the sealed shared SDK opening."""

# ruff: noqa: E402
from pathlib import Path
import json
import os
import sys

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
# Old scorers require their pinned source until the parent finishes. For concurrent
# recovery the same new sources may run from a digest-checked staging directory.
STAGE = ROOT / "runs/v353r2-stage"
SOURCE = STAGE if STAGE.is_dir() else ROOT / "src"
sys.path[:0] = [str(SOURCE), str(HERE.parent), str(ROOT / "tools")]
from proworksim_coding import actor
import native_v353 as parent
from native_v353 import pilot, read, write, digest, LIFETIME
from measure_v353 import measure, aggregate

PROFILE = "v353r2"
MODEL_ROOT = ROOT / "runs/r2"
OLD = ROOT / "runs/local-v353r1"
ART = ROOT / "artifacts/local-v353r2"
PLAN = ART / "protocol.json"
PREV = ROOT / "artifacts/local-v353r1/protocol.json"
CONTROL = ART / "controls.json"


def admission(units):
    other = {}
    for row in (OLD / "progress.jsonl").read_text().splitlines():
        if not row.endswith("}"):
            continue
        e = json.loads(row)
        if e["event"] == "loading":
            other[e["uid"]] = e
        elif e["event"] == "released":
            other.pop(e["uid"], None)
    return parent.admission({**other, **units})[:1]


def freeze():
    if PLAN.exists():
        raise FileExistsError(PLAN)
    spec = read(PREV)
    jobs = []
    cases = []
    for row in read(CONTROL)["results"]:
        iid, key = row["task"], row["arm"]
        seed = spec["arms"][key]["seed"]
        f = OLD / "generation" / key / iid
        if (
            not row["next_command_passed"]
            or [iid, key] not in spec["jobs"]
            or not key.startswith("G01-")
        ):
            raise ValueError("not a verified recovery")
        if (f / "terminal.json").exists() or (OLD / "scores" / key / iid / "score.json").exists():
            raise ValueError("final record exists")
        interruption = read(f / "interruption.json")
        meta = read(f / "arm.json")
        path = OLD / "opening" / str(seed) / iid
        if meta["opening"] != read(path / "sealed.json") or meta["opening"]["hash"] != digest(
            path / "boundary.json"
        ):
            raise ValueError("wrong opening")
        jobs.append([iid, key])
        cases.append(
            dict(
                task=iid,
                arm=key,
                seed=seed,
                opening_hash=meta["opening"]["hash"],
                opening_tokens=meta["opening"]["tokens"],
                original_interruption=interruption,
                original_branch_tokens=meta["physical_worker_branch"],
            )
        )
    files = dict(spec["files"])
    for p in [HERE, HERE.with_name("check_v353r2.py"), PREV, CONTROL]:
        files[str(p.relative_to(ROOT))] = digest(p)
    for name in ("actor.py", "worker.py"):
        files["src/proworksim_coding/" + name] = digest(SOURCE / "proworksim_coding" / name)
    write(
        PLAN,
        dict(
            jobs=jobs,
            cases=cases,
            arms={k: spec["arms"][k] for i, k in jobs},
            files=files,
            recovery="one independent branch per interrupted cell from the original opening; retain original costs and unknowns",
            **{
                k: spec[k]
                for k in (
                    "model",
                    "revision",
                    "dtype",
                    "thinking",
                    "context",
                    "worker_output",
                    "osa_output",
                    "team_tokens",
                    "max_cards",
                    "api",
                    "attempts_per_cell",
                )
            },
        ),
    )


def validate(plan):
    if Path(actor.__file__).resolve() != (SOURCE / "proworksim_coding/actor.py").resolve():
        raise ValueError("wrong actor source")
    for name, h in plan["files"].items():
        path = SOURCE / name[4:] if name.startswith("src/proworksim_coding/") else ROOT / name
        if digest(path) != h:
            raise ValueError("changed source " + name)


def generate(plan, iid, key, slot):
    case = next(x for x in plan["cases"] if (x["task"], x["arm"]) == (iid, key))
    src = OLD / "opening" / str(case["seed"]) / iid
    dest = pilot.WORK / "opening" / str(case["seed"]) / iid
    dest.parent.mkdir(parents=True, exist_ok=True)
    if (
        digest(src / "boundary.json") != case["opening_hash"]
        or read(src / "sealed.json")["hash"] != case["opening_hash"]
    ):
        raise ValueError("opening changed")
    # Exclusive link also consumes this recovery identity before any model call.
    dest.symlink_to(src.resolve(), target_is_directory=True)
    return parent.generate(plan, iid, key, slot)


def report(plan):
    result = measure(pilot.WORK, plan)
    result["physical_with_returned_account"] = sum(x["branch"] or 0 for x in result["rows"])
    result["reused_openings"] = len(plan["jobs"])
    result["original_interrupted_branch_tokens"] = sum(
        x["original_branch_tokens"] for x in plan["cases"]
    )
    write(pilot.WORK / "metrics.json", result)
    if (OLD / "combined.json").is_file():
        allrows = read(OLD / "combined.json")["rows"]
        recovered = {(x["task"], x["arm"]): x for x in result["rows"] if x["code"] is not None}
        for row in allrows:
            k = row["task"], row["arm"]
            if k in recovered:
                if (
                    row["code"] is not None
                    or recovered[k]["opening"]["hash"] != row["opening"]["hash"]
                ):
                    raise ValueError("conflicting endpoint or opening")
                row.update(recovered[k], recovered=True)
        write(
            pilot.WORK / "supplemented.json",
            dict(
                rows=allrows,
                paired=aggregate(allrows),
                original_physical=read(OLD / "combined.json")["physical_with_returned_account"],
                added_physical=result["physical_with_returned_account"],
            ),
        )


def main(op, *args):
    if not os.getuid():
        raise RuntimeError("ordinary user only")
    os.umask(0o077)
    parent.configure(PROFILE, HERE)
    pilot.RUN = parent.base.RUN
    if op == "freeze":
        return freeze()
    plan = read(PLAN)
    validate(plan)
    if op == "launch":
        MODEL_ROOT.mkdir()
        (MODEL_ROOT / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        return pilot.launch(lifetime=LIFETIME)
    if op == "serve":
        pilot.resources.WORK = MODEL_ROOT / "local-v326r1"
        if (MODEL_ROOT / "local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("wrong model path")
        return parent.serve("v353", *args)
    if op == "queue":
        with (pilot.WORK / "recovery.lock").open("x"):
            pilot.queue(plan, admission=admission, lifetime=LIFETIME - 300)
            return report(plan)
    if op == "report":
        return report(plan)
    iid, key, slot = args
    if [iid, key] not in plan["jobs"]:
        raise ValueError("not a recovery cell")
    if op == "generate":
        return generate(plan, iid, key, slot)
    if op == "score":
        return parent.base.scorer().score(
            iid, key, pilot.LABEL, pilot.LABEL, frozen_panel=parent.PANEL
        )
    raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
