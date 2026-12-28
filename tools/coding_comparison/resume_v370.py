"""Continue the Dec 27 paused panel exactly once. Run from the data checkout."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

# The scorer and inference services enable PYTHONSAFEPATH.
HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import native_v370 as original  # noqa: E402
from native_v370 import P, r, PLAN  # noqa: E402

PAUSE = r.CODE / "artifacts/local-v370-online/pause.json"
FROZEN = "90b8570695ac1169eec8094c8d175be8434b26a174ccf12a747e642164da9234"


def key(item):
    return item["task"], item["arm"]


def load_boundary(item, prefix, plan, model):
    from proworksim_coding import pool

    iid, arm = key(item)
    public = r.base.public_task(r.CODE / plan["panel"], iid)
    if r.digest(prefix / "boundary.json") != item["sha256"]:
        raise ValueError(f"checkpoint changed: {iid} {arm}")
    # take_boundary consumes its input. Never consume the archived original.
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        shutil.copyfile(prefix / "boundary.json", scratch / "boundary.json")
        (scratch / "patches").symlink_to(prefix / "patches")
        saved = pool.take_boundary(scratch, public, arm.split("-")[0], model)
    if model.used != r.read(prefix / "arm.json")["logical"]:
        raise ValueError("mismatched prefix usage")
    return public, saved


def preflight(plan, saved, done):
    from proworksim_coding.flow_runtime import restore
    from proworksim_coding.records import validate_restore

    root = P.WORK
    if not (root / "PAUSE").is_file() or (root / "pause-1").exists():
        raise ValueError("not the original pause")
    if original.IPC.joinpath("local-v353").resolve() != root.resolve():
        raise ValueError("wrong IPC root")
    for iid, arm in plan["jobs"]:
        d = root / "generation" / arm / iid
        score = root / "scores" / arm / iid / "score.json"
        if (iid, arm) in done:
            if not (d / "terminal.json").exists() or type(r.read(score)["resolved"]) is not bool:
                raise ValueError("missing completed result")
        elif (iid, arm) in saved:
            if score.exists() or (d / "terminal.json").exists():
                raise ValueError("already closed")
            model = r.Local(None, d, plan["team_tokens"], plan["model"], int(arm.split("-")[1]))
            _, boundary = load_boundary(saved[iid, arm], d, plan, model)
            t, _, _ = restore(boundary)
            validate_restore(t)
        elif d.exists() or score.exists():
            raise ValueError("unexpected prior attempt")
    print(
        "verified",
        len(done),
        "scored,",
        len(saved),
        "paused,",
        len(plan["jobs"]) - len(done) - len(saved),
        "new",
    )


def continue_one(item, slot, plan):
    from proworksim_coding import pool

    iid, arm = key(item)
    group, seed = arm.split("-")
    d = P.WORK / "generation" / arm / iid
    prefix = P.WORK / "pause-1" / "generation" / arm / iid
    prefix.parent.mkdir(parents=True, exist_ok=True)
    model = r.Local(
        P.WORK / f"runtime-Q-{slot}/inference.sock",
        d,
        plan["team_tokens"],
        plan["model"],
        int(seed),
    )
    model.delivery_guard = True
    public, boundary = load_boundary(item, d, plan, model)
    old = r.read(d / "arm.json")
    d.rename(prefix)
    start = time.monotonic()
    try:
        term = pool.run(public, group, model, d, boundary=boundary)
        if not term["tokens"] == model.used <= model.budget:
            raise ValueError("incorrect cumulative usage")
    finally:
        if d.is_dir():
            seconds = time.monotonic() - start
            # Keep one full timeline (SDK restore), one copy of every UUID in the
            # measured request tree and the original prefix outside that tree.
            for path in (prefix / "calls").glob("*/*"):
                dest = d / "calls" / path.parent.name / path.name
                shutil.copytree(path, dest, copy_function=os.link)
            for path in (prefix / "patches").glob("*.diff"):
                dest = d / "patches" / path.name
                if not dest.exists():
                    os.link(path, dest)
            r.write(
                d / "arm.json",
                dict(
                    old,
                    seconds=old["seconds"] + seconds,
                    logical=model.used,
                    prefix_tokens=old["logical"],
                    prefix_seconds=old["seconds"],
                ),
            )


def queue(plan, saved, done):
    from measure_v368 import publish

    preflight(plan, saved, done)
    root = P.WORK
    archive = root / "pause-1"
    archive.mkdir()
    for path in [
        *root.glob("runtime-Q-*"),
        *[
            root / name
            for name in (
                "summary.json",
                "metrics.json",
                "audit",
                "blind.json",
                "linkage.json",
                "progress.jsonl",
            )
        ],
        *(root / f"{iid}-{arm}-generate.log" for iid, arm in saved),
    ]:
        if path.exists():
            path.rename(archive / path.name)
    (root / "PAUSE").rename(archive / "PAUSE")
    jobs = [j for j in plan["jobs"] if tuple(j) not in done]
    P.log("resume", saved=len(saved), scored=len(done), queued=len(jobs))
    P.queue(
        dict(plan, jobs=jobs),
        admission=r.admit,
        capacity_check=r.capacity,
        lifetime=r.LIFE - 300,
        max_cards=plan["max_cards"],
    )
    rows = {key(v): v for v in r.read(archive / "summary.json") if key(v) in done}
    rows.update({key(v): v for v in r.read(root / "summary.json")})
    r.write(root / "summary.json", [rows[tuple(j)] for j in plan["jobs"]])
    publish(root, plan, r.CODE)


def main(op, *args):
    if not os.getuid() or not (r.DATA / "runs/benchmark-intake-20261130").is_dir():
        raise ValueError("ordinary data checkout required")
    os.umask(0o077)
    if r.digest(PLAN) != FROZEN:
        raise ValueError("changed plan")
    plan = r.read(PLAN)
    manifest = r.read(PAUSE)
    saved = {key(x): x for x in manifest["saved"]}
    done = set(map(key, manifest["scored"]))
    if op == "generate" and tuple(args[:2]) in done:
        raise ValueError("already scored")
    if op in ("serve", "score", "scorecheck") or (
        op == "generate" and tuple(args[:2]) not in saved
    ):
        return original.main(op, *args)
    if Path(sys.executable) != r.PY:
        os.execv(str(r.PY), [str(r.PY), str(HERE), op, *args])
    r.configure("v370", HERE)
    P.ROOT = P.host.ROOT = r.DATA
    P.RUN = r.base.RUN
    for root, files in ((r.CODE, plan["files"]), (r.CACHE / "src/asyncode-sdk", plan["sdk_files"])):
        for name, digest in files.items():
            if r.digest(root / name) != digest:
                raise ValueError(name)
    if op == "generate":
        return continue_one(saved[tuple(args[:2])], args[2], plan)
    if op == "check":
        return preflight(plan, saved, done)
    if op == "launch":
        from proworksim_coding.actor import DOCKER

        preflight(plan, saved, done)
        images = {
            r.base.public_task(r.CODE / plan["panel"], iid)["actor_image"] for iid in plan["tasks"]
        }
        subprocess.run(
            [*DOCKER, "image", "inspect", *sorted(images)], stdout=subprocess.DEVNULL, check=True
        )
        print(
            P.host.unit_start(
                P.UNIT + ".service", [str(r.PY), str(HERE), "queue"], 1800, 96, r.LIFE
            )
        )
    elif op == "queue":
        queue(plan, saved, done)
    else:
        raise ValueError(op)


if __name__ == "__main__":
    main(*sys.argv[1:])
