"""Freeze a bandwidth-minimal 12-repository panel, deduplicate layers, and isolate per-image admission failures."""

from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path
from collections import Counter, defaultdict
import fcntl
import json
import os
import subprocess
import shutil
import sys
import time

from stage_featurebench_image_v291 import (
    DEST,
    ROOT,
    CACHE,
    RUN,
    IMAGE,
    manifest,
    get_blob,
    load_pinned,
)

PLAN = DEST / "featurebench-12-plan.json"
RESULT = DEST / "featurebench-12-admission.json"
LOCAL = RUN / "batch12"
STORE = LOCAL / "blobs"
SMOKE = ROOT / "tools/coding_comparison/check_featurebench_workspace_v291.py"


def write(path, value):
    temp = path.with_suffix(".partial-json")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    os.replace(temp, path)


def plan(inventory):
    tasks = inventory["tasks"]
    profiles = {
        r["task"]: r
        for r in json.loads((DEST / "featurebench-static-admission.json").read_text())["profiles"]
    }
    groups = defaultdict(list)
    for task in tasks:
        if profiles[task["task"]]["level"] == 1:
            groups[task["repo"]].append(task)
    # Purely environmental criterion. Do not use scores, hidden tests or model outcomes.
    best = None
    for repos in combinations(sorted(groups), 12):
        rows = [r for repo in repos for r in groups[repo]]
        if len(rows) < 48:
            continue
        images = {r["image"] for r in rows}
        layers = {
            l["digest"]: l["bytes"] for name in images for l in inventory["images"][name]["layers"]
        }
        key = (sum(layers.values()), repos)
        if best is None or key < best:
            best = key
    size, repos = best
    available = set()
    selected = []
    while len(selected) < 12:
        candidates = []
        for repo in repos:
            if repo in {r["repo"] for r in selected}:
                continue
            ts = groups[repo]
            image = ts[0]["image"]
            if {r["image"] for r in ts} != {image}:
                raise ValueError("Repository has multiple image profiles")
            ls = inventory["images"][image]["layers"]
            incremental = sum(l["bytes"] for l in ls if l["digest"] not in available)
            sample = min(ts, key=lambda r: r["task"])
            candidates.append((incremental, repo, image, ls, sample, len(ts)))
        inc, repo, image, ls, sample, n = min(candidates, key=lambda v: v[:2])
        available.update(l["digest"] for l in ls)
        selected.append(
            dict(
                repo=repo,
                image=image,
                instance=sample["task"],
                level1_tasks=n,
                requires_gpu=profiles[sample["task"]]["need_gpu"],
                additional_layer_bytes=inc,
            )
        )
    assert sum(v["additional_layer_bytes"] for v in selected) == size
    return dict(
        source="FeatureBench task and manifest inventory, Level 1",
        criterion="Minimum unique compressed layer bytes among 12 eligible repositories with at least 48 candidate tasks. One official workspace smoke per repository; no scores or worker calls.",
        unique_layer_bytes=size,
        repositories=selected,
        batches=[selected[i : i + 4] for i in range(0, 12, 4)],
    )


def run():
    inventory = json.loads((DEST / "featurebench-environment.json").read_text())
    p = plan(inventory)
    if PLAN.exists() and json.loads(PLAN.read_text()) != p:
        raise ValueError("Environmental plan changed")
    write(PLAN, p)
    if "--plan" in sys.argv:
        return
    LOCAL.mkdir(exist_ok=True, parents=True)
    STORE.mkdir(exist_ok=True)
    lock = (LOCAL / "coordinator.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    pkgdir = CACHE / "blobs/sha256"
    pkg = inventory["images"][IMAGE]
    packagelayers = {i["digest"] for i in pkg["layers"]} | {pkg["config"]}
    states = {}
    if RESULT.exists():
        states = json.loads(RESULT.read_text()).get("images", {})

    def save():
        write(
            RESULT,
            dict(
                images=states,
                coverage=Counter(v["status"] for v in states.values()),
                target=12,
                worker_calls=0,
                official_scores=0,
            ),
        )

    def acquire(img, blob):
        digest = blob["digest"]
        if digest in packagelayers:
            # The existing pilot is the sole writer for those identities.
            path = pkgdir / digest[7:]
            while not path.exists():
                time.sleep(15)
            if path.stat().st_size != blob["size"]:
                raise ValueError("Invalid inherited pilot blob")
            return path
        for attempt in range(2):
            try:
                return get_blob(img, blob, STORE)
            except (OSError, subprocess.SubprocessError, RuntimeError):
                if attempt:
                    raise
                time.sleep(8)

    # Unique transfer futures across all twelve and a single importer. Never cancel sibling images on failure.
    if shutil.disk_usage(STORE).free < p["unique_layer_bytes"] + 32 * 2**30:
        raise RuntimeError("Insufficient cache space for planned distinct layers")
    with (
        ThreadPoolExecutor(6) as network,
        ThreadPoolExecutor(len(packagelayers)) as inherited,
        ThreadPoolExecutor(1) as importer,
    ):
        transfers = {}
        pending = {}

        def admit(r, spec, fs):
            name = r["image"]
            paths = {k: f.result() for k, f in fs.items()}
            if name == IMAGE:
                # Allow the existing pilot's ongoing Docker import to publish its receipt first.
                flag = DEST / "featurebench-smallest-import.json"
                for _ in range(120):
                    if flag.exists():
                        break
                    active = False
                    for proc in Path("/proc").glob("[0-9]*/cmdline"):
                        try:
                            cmd = proc.read_bytes().split(b"\0")
                        except OSError:
                            continue
                        if b"tools/coding_comparison/stage_featurebench_image_v291.py" in cmd:
                            active = True
                            break
                    if not active:
                        break
                    time.sleep(10)
            inspected = load_pinned(name, spec, paths)
            output = DEST / ("featurebench-smoke-" + r["instance"] + ".json")
            if not output.exists() or json.loads(output.read_text()).get("status") not in (
                "isolated_workspace_and_public_entry_verified",
                "workspace_verified_gpu_unavailable",
            ):
                cmd = [
                    str(ROOT / "runs/benchmark-intake-20261130/venvs/featurebench/bin/python"),
                    str(SMOKE),
                    "--image",
                    name,
                ]
                with (LOCAL / (name.split("/")[-1] + ".log")).open("a") as log:
                    subprocess.run(
                        cmd, stdout=log, stderr=subprocess.STDOUT, timeout=900, check=False
                    )
            proof = json.loads(output.read_text())
            return dict(
                status=proof["status"],
                image_id=inspected["image_id"],
                instance=r["instance"],
                receipt=str(output.relative_to(ROOT)),
            )

        # Keep the pilot's writer separate, and enqueue all other jobs before waiting for it.
        for r in p["repositories"]:
            name = r["image"]
            if states.get(name, {}).get("status") in (
                "isolated_workspace_and_public_entry_verified",
                "workspace_verified_gpu_unavailable",
            ):
                continue
            try:
                spec = manifest(name, inventory["images"][name])
                fs = {}
                for b in sorted(
                    [spec["config"], *spec["layers"]],
                    key=lambda x: (x["digest"] in packagelayers, -x["size"]),
                ):
                    k = b["digest"]
                    if k not in transfers and k not in packagelayers:
                        transfers[k] = network.submit(acquire, name, b)
                    fs[k] = b
                pending[name] = (r, spec, fs)
                states[name] = dict(status="acquiring", instance=r["instance"])
            except Exception as e:
                states[name] = dict(
                    status="manifest_unresolved", error_type=type(e).__name__, error=str(e)[:180]
                )
            save()
        # Waits for inherited pilot data cannot occupy the network pool.
        for name, (r, spec, fs) in pending.items():
            for k, b in fs.items():
                if k not in transfers:
                    transfers[k] = inherited.submit(acquire, name, b)
        # Submit each ready image independently, even if an earlier repository is still downloading.
        imports = {}
        while pending or imports:
            for name, (r, spec, fs) in list(pending.items()):
                if all(transfers[k].done() for k in fs):
                    imports[importer.submit(admit, r, spec, {k: transfers[k] for k in fs})] = name
                    states[name]["status"] = "import_or_smoke"
                    del pending[name]
                    save()
            for f, name in list(imports.items()):
                if f.done():
                    try:
                        states[name] = f.result()
                    except Exception as e:
                        states[name] = dict(
                            status="unresolved", error_type=type(e).__name__, error=str(e)[:180]
                        )
                    del imports[f]
                    save()
            if pending or imports:
                time.sleep(12)


if __name__ == "__main__":
    run()
