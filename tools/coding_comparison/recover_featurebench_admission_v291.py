"""Recover an individually closed admission failure, keeping immutable source layers and first receipts."""

import argparse
import fcntl
import json
import subprocess
from stage_featurebench_image_v291 import (
    CACHE,
    DEST,
    ROOT,
    RUN,
    HOST,
    get_blob,
    load_pinned,
    manifest,
)
from stage_featurebench_panel_v291 import PLAN, RESULT, STORE, SMOKE


def run(image):
    plan = json.loads(PLAN.read_text())
    task = next(x for x in plan["repositories"] if x["image"] == image)
    inventory = json.loads((DEST / "featurebench-environment.json").read_text())["images"]
    state = json.loads(RESULT.read_text())["images"][image]
    if state["status"] not in (
        "unresolved",
        "manifest_unresolved",
        "technical_unknown",
        "workspace_verified_gpu_unavailable",
    ):
        raise ValueError("Repository still in flight or already admitted")
    guard = (RUN / "batch12" / (image.split("/")[-1] + ".recovery.lock")).open("a")
    fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
    hosts = (HOST, "https://docker.1ms.run")
    record = inventory[image]
    for host in hosts:
        try:
            spec = manifest(image, record, host)
            break
        except (OSError, RuntimeError, subprocess.SubprocessError):
            if host == hosts[-1]:
                raise
    fallback = []
    paths = {}
    for b in [spec["config"], *spec["layers"]]:
        digest = b["digest"]
        name = digest[7:]
        with (STORE / (name + ".repair.lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            paths[digest] = next(
                (
                    folder / name
                    for folder in (STORE, CACHE / "blobs/sha256")
                    if (folder / name).is_file() and (folder / name).stat().st_size == b["size"]
                ),
                None,
            )
            if paths[digest] is not None:
                continue
            for host in hosts:
                try:
                    paths[digest] = get_blob(image, b, STORE, host)
                    fallback.append(dict(digest=digest, bytes=b["size"], source=host))
                    break
                except (OSError, RuntimeError, ValueError, subprocess.SubprocessError):
                    if host == hosts[-1]:
                        raise
    load_pinned(image, spec, paths)
    cmd = [
        str(ROOT / "runs/benchmark-intake-20261130/venvs/featurebench/bin/python"),
        str(SMOKE),
        "--image",
        image,
    ]
    r = subprocess.run(cmd, timeout=900)
    (DEST / ("featurebench-recovery-" + task["instance"] + ".json")).write_text(
        json.dumps(
            dict(
                task=task["instance"],
                first_status=state,
                restored_layers=fallback,
                smoke_exit=r.returncode,
                official_scores=0,
                model_calls=0,
            ),
            indent=2,
        )
        + "\n"
    )
    return r.returncode


def finish_closed_batch():
    # Wait for the normal image workers without holding any network permits.
    with (RUN / "batch12/coordinator.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
    plan = json.loads(PLAN.read_text())["repositories"]
    states = json.loads(RESULT.read_text())["images"]
    errors = []
    for rec in plan:
        f = DEST / ("featurebench-smoke-" + rec["instance"] + ".json")
        if f.exists():
            proof = json.loads(f.read_text())
            if proof.get("status") == "isolated_workspace_and_public_entry_verified" and proof.get(
                "own_container_removed"
            ):
                continue
        label = states.get(rec["image"], {}).get("status")
        if label not in (
            "unresolved",
            "manifest_unresolved",
            "technical_unknown",
            "workspace_verified_gpu_unavailable",
        ):
            errors.append([rec["repo"], label])
            continue
        try:
            if run(rec["image"]):
                errors.append([rec["repo"], "workspace control failed"])
        except Exception as exc:
            errors.append([rec["repo"], type(exc).__name__, str(exc)[:220]])
    from summarize_featurebench_admission_v291 import main as summarize

    summarize()
    print("Outstanding", errors)
    return int(bool(errors))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--outstanding", action="store_true")
    group.add_argument("image", nargs="?")
    opts = cli.parse_args()
    raise SystemExit(finish_closed_batch() if opts.outstanding else run(opts.image))
