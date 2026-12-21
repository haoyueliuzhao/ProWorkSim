"""Resume unstarted v353 cells only, with a revised BUILD for new shared checkpoints."""

# ruff: noqa: E402
import fcntl
import json
import os
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE.parent), str(ROOT / "src"), str(ROOT / "tools")]
import native_v353 as parent
from native_v353 import pilot, read, write, digest, LIFETIME
from check_v353r1 import public, revision, OLD, ART, OpeningModel, opening
from measure_v353 import measure, aggregate
from proworksim_coding.coordination import edges

PROFILE = "v353r1"
PLAN = ART / "protocol.json"
CHECK = ART / "routing.json"
# Keep the verified v353 serving settings. Isolate its socket/cache namespace from v353.
MODEL_ROOT = ROOT / "runs" / "r1"


def history():
    return [
        json.loads(s) for s in (OLD / "progress.jsonl").read_text().splitlines() if s.endswith("}")
    ]


def started():
    return [[e["task"], e["arm"]] for e in history() if e["event"] == "generate"]


def admission(units):
    # The paused scheduler drains already-running branches. Its cards still count.
    other = {}
    for e in history():
        if e["event"] == "loading":
            other[e["uid"]] = e
        elif e["event"] == "released":
            other.pop(e["uid"], None)
    return parent.admission({**other, **units})


def freeze():
    if PLAN.exists() or not (OLD / "PAUSE").is_file():
        raise RuntimeError("expected paused parent and no prior continuation")
    check = read(CHECK)
    original = read(parent.PLAN)
    retry = read(ART / "fields.json")
    if (
        any(retry["files"].get(path) != h for path, h in revision().items())
        or [x["task"] for x in check["cases"]] != original["tasks"][:4]
    ):
        raise ValueError("unverified revision")
    if retry["replayed_first"] not in {x["attempts"][0]["request"] for x in check["cases"]}:
        raise ValueError("unverified revision")
    active = started()
    if len(active) != len({tuple(x) for x in active}) or not all(
        x in original["jobs"] for x in active
    ):
        raise ValueError("unexpected original attempts")
    remaining = [x for x in original["jobs"] if x not in active]
    sealed = {}
    for iid, key in active:
        seed = original["arms"][key]["seed"]
        rel = f"{seed}/{iid}"
        path = OLD / "opening" / rel
        meta = read(path / "sealed.json")
        if digest(path / "boundary.json") != meta["hash"]:
            raise ValueError("changed opening")
        sealed[rel] = meta["hash"]
    for iid, key in remaining:
        if (OLD / "generation" / key / iid).exists():
            raise ValueError("unaccounted generation")
    files = {
        **original["files"],
        **retry["files"],
        str((ART / "fields.json").relative_to(ROOT)): digest(ART / "fields.json"),
        str(HERE.relative_to(ROOT)): digest(HERE),
        str(CHECK.relative_to(ROOT)): digest(CHECK),
    }
    write(
        PLAN,
        dict(
            original,
            jobs=remaining,
            already_started=active,
            old_openings=sealed,
            files=files,
            revision_scope="BUILD only for unopened task/seed blocks. Retain original checkpoints and outcomes. Exclude diagnostic attempts from trial.",
        ),
    )


def validate(plan):
    for path, h in plan["files"].items():
        if digest(ROOT / path) != h:
            raise ValueError("source changed " + path)


def classify_opening(path, point):
    records = [json.loads(s) for s in (path / "opening-review.jsonl").read_text().splitlines()]
    t = point["timeline"]
    events = [e for e in t["events"] if e["event_type"] == "assessment"]
    if [r["request"] for r in records] != [e["request"] for e in events]:
        raise ValueError("opening records not aligned")
    accepted = bool(events and events[-1]["status"] == "accepted")
    cleaned = bool(accepted and records[-1]["removed_contacts"])
    stage = (
        "fallback"
        if not accepted
        else "retry"
        if len(events) > 1
        else "filtered"
        if cleaned
        else "first"
    )
    routes = edges(t["plan"])
    return dict(
        stage=stage,
        filtered_at_acceptance=cleaned,
        attempts=len(events),
        members=len(t["plan"]["team"]),
        routes=sorted(routes),
        reciprocal_pairs=sum(a < b and (b, a) in routes for a, b in routes),
    )


def ensure_opening(plan, iid, key, slot):
    seed = plan["arms"][key]["seed"]
    rel = f"{seed}/{iid}"
    path = pilot.WORK / "opening" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(iid + ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if rel in plan["old_openings"]:
            old = OLD / "opening" / rel
            if not path.exists():
                path.symlink_to(old.resolve(), target_is_directory=True)
            if (
                path.resolve() != old.resolve()
                or read(path / "sealed.json")["hash"] != plan["old_openings"][rel]
            ):
                raise ValueError("wrong inherited opening")
        elif not path.exists():
            model = OpeningModel(
                pilot.WORK / f"runtime-Q-{slot}/inference.sock",
                path,
                plan["team_tokens"],
                plan["model"],
                seed,
            )
            start = time.time()
            point = opening(public(iid), model, path)
            if point["remaining"] != model.remaining:
                raise ValueError("opening accounting")
            write(
                path / "sealed.json",
                dict(
                    hash=digest(path / "boundary.json"),
                    seed=seed,
                    tokens=model.used,
                    seconds=time.time() - start,
                    build=classify_opening(path, point),
                ),
            )
        # Never let a failed R1 opening silently enter the earlier builder.
        if not (path / "sealed.json").is_file():
            raise ValueError("unsealed opening")


def finish(plan):
    data = measure(pilot.WORK, plan)
    reused = sum(
        read(p / "sealed.json")["tokens"]
        for p in (pilot.WORK / "opening").glob("*/*")
        if p.is_symlink()
    )
    data["physical_with_returned_account"] -= reused
    data["reused_opening_tokens"] = reused
    data["openings"] -= sum(p.is_symlink() for p in (pilot.WORK / "opening").glob("*/*"))
    write(pilot.WORK / "metrics.json", data)
    old = measure(OLD, dict(plan, jobs=plan["already_started"]))
    rows = old["rows"] + data["rows"]
    for x in rows:
        x["seed"] = plan["arms"][x["arm"]]["seed"]
        x["opening_version"] = (
            "v353" if f"{x['seed']}/{x['task']}" in plan["old_openings"] else "v353r1"
        )
    write(
        pilot.WORK / "combined.json",
        dict(
            rows=rows,
            paired=aggregate(rows),
            by_opening={
                k: aggregate([r for r in rows if r["opening_version"] == k])
                for k in ("v353", "v353r1")
            },
            physical_with_returned_account=old["physical_with_returned_account"]
            + data["physical_with_returned_account"],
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
    if op in ("launch", "recover_empty"):
        ipc = MODEL_ROOT / "local-v353" / "runtime-Q-0" / ("a" * 36)
        if len(os.fsencode(ipc)) > 107:
            raise ValueError("vLLM IPC socket path exceeds Linux limit")
        if started() != plan["already_started"] or not (OLD / "PAUSE").exists():
            raise ValueError("parent no longer paused at this cut")
        MODEL_ROOT.mkdir()
        (MODEL_ROOT / "local-v353").symlink_to(pilot.WORK, target_is_directory=True)
        if op == "recover_empty":
            root = pilot.WORK
            rows = [json.loads(line) for line in (root / "progress.jsonl").read_text().splitlines()]
            if (
                not (root / "PAUSE").exists()
                or rows[-1]["event"] != "finished"
                or any(e["event"] in ("generate", "score", "ready") for e in rows)
            ):
                raise ValueError("not an empty service")
            if any(
                (root / k).exists() and any((root / k).iterdir())
                for k in ("opening", "generation", "scores")
            ):
                raise ValueError("existing trial data")
            stash = root / "ipc-startup"
            stash.mkdir()
            for name in (
                "progress.jsonl",
                "summary.json",
                "metrics.json",
                "combined.json",
                "PAUSE",
                "resume.lock",
            ):
                if (root / name).exists():
                    (root / name).rename(stash / name)
            for runtime in root.glob("runtime-Q-*"):
                runtime.rename(stash / runtime.name)
            return print(
                pilot.host.unit_start(
                    pilot.UNIT + ".service",
                    ["/usr/bin/python3", str(HERE), "queue"],
                    1800,
                    96,
                    LIFETIME,
                )
            )
        return pilot.launch(lifetime=LIFETIME)
    if op == "serve":
        pilot.resources.WORK = MODEL_ROOT / "local-v326r1"
        if pilot.resources.WORK.with_name("local-v353").resolve() != pilot.WORK.resolve():
            raise ValueError("unexpected model directory")
        return parent.serve("v353", *args)
    if op == "queue":
        with (pilot.WORK / "resume.lock").open("x"):
            if started() != plan["already_started"]:
                raise ValueError("changed parent queue")
            pilot.queue(plan, admission=admission, lifetime=LIFETIME - 300)
            return finish(plan)
    iid, key, slot = args
    if [iid, key] not in plan["jobs"]:
        raise ValueError("outside remaining jobs")
    if op == "generate":
        ensure_opening(plan, iid, key, slot)
        return parent.generate(plan, iid, key, slot)
    if op == "score":
        return parent.base.scorer().score(
            iid, key, pilot.LABEL, pilot.LABEL, frozen_panel=parent.PANEL
        )
    raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
