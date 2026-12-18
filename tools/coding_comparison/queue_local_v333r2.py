"""Independent local recovery. Wait for released slots and never stop a parent service."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import fcntl
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).parent))
import peer_trial_v326 as profile
import queue_local_v326 as queue
from run_local_v333r2 import WORK, GEN, HERE, BASE, PARENT, PLAN, eligible, verify, read

VERSION = "v333r2"
PARENT_WORK = PARENT.parents[1]
LAUNCH = [*queue.LAUNCH, str(HERE)]


def write(p, data):
    with p.open("x") as f:
        json.dump(data, f, indent=2)


def event(name, **details):
    data = json.dumps(dict(time=time.time(), event=name, **details))
    print(data, flush=True)
    with (WORK / "events.jsonl").open("a") as f:
        f.write(data + "\n")


def active_parent():
    active = set()
    for slot in read(BASE)["physical_slots"]:
        if (
            subprocess.run(
                [
                    "systemctl",
                    "--user",
                    "is-active",
                    "--quiet",
                    f"proworksim-v333r1-q{slot}.service",
                ]
            ).returncode
            == 0
        ):
            active.add(int(read(PARENT_WORK / f"runtime-Q-{slot}" / "launch.json")["gpu"]))
    return active


def start(replica, card):
    unit = f"proworksim-{VERSION}-q{replica}.service"
    ident = queue.unit_start(
        unit,
        [*queue.LAUNCH, str(Path(__file__).resolve()), "serve", str(card), str(replica)],
        600,
        48,
        28800,
    )
    return unit, ident


def invoke(task, stage):
    cmd = [*LAUNCH, stage, task, "Q-D"]
    with (GEN / "logs" / f"{stage}-{task}.log").open("xb") as log:
        result = subprocess.run(
            cmd,
            cwd=queue.ROOT,
            env=dict(os.environ, TMPDIR=str(GEN / "scratch")),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    d = GEN / "Q-D" / task
    if result.returncode:
        return "exit_" + str(result.returncode)
    if stage == "worker":
        return read(d / "generation-status.json")["status"]
    result = read(d / "endpoints.json")
    return (
        "graded"
        if all(type(result[k]["resolved"]) is bool for k in ("code", "delivery"))
        else "score_unknown"
    )


def schedule():
    verify()
    queue.WORK = WORK
    queue.VERSION = "v333r1"
    if (WORK / "events.jsonl").exists():
        raise RuntimeError("Recovery already launched")
    for d in (WORK / "admitted", GEN / "logs", GEN / "scratch"):
        d.mkdir(parents=True, exist_ok=True)
    candidates = read(PLAN)["candidates"]
    event("watching", parent=str(PARENT))
    deadline = time.monotonic() + 14 * 3600
    slots = {}
    inflight = {}
    admitted = {}
    results = {}
    tried = set()

    def stop(index):
        slot = slots.pop(index)
        if queue.invocation(slot["unit"]) == slot["identity"]:
            subprocess.run(["systemctl", "--user", "stop", slot["unit"]], check=True)
        event("released", replica=index)

    try:
        with ThreadPoolExecutor(8) as workers, ThreadPoolExecutor(2) as graders:
            while time.monotonic() < deadline:
                for future in list(inflight):
                    if not future.done():
                        continue
                    task, stage, idx = inflight.pop(future)
                    try:
                        status = future.result()
                    except Exception as exc:
                        status = repr(exc)
                    results[task] = status
                    event(status, task=task, stage=stage)
                    if stage == "worker" and status == "closed":
                        inflight[graders.submit(invoke, task, "score")] = (task, "score", idx)
                pending = []
                for task in candidates:
                    if task in admitted:
                        continue
                    try:
                        prior = eligible(task)
                    except (OSError, ValueError, KeyError):
                        continue
                    if prior:
                        pending.append(prior)
                if (GEN / "PAUSE").exists() or (PARENT.parent / "PAUSE").exists():
                    break
                for idx, slot in list(slots.items()):
                    if slot["capacity"]:
                        continue
                    if (
                        queue.invocation(slot["unit"]) != slot["identity"]
                        or time.monotonic() - slot["start"] > 800
                    ):
                        stop(idx)
                        continue
                    log = WORK / f"runtime-Q-{idx}" / "service.log"
                    if not log.exists():
                        continue
                    text = log.read_text(errors="replace")
                    if "Application startup complete" not in text:
                        continue
                    try:
                        size = profile.cache_capacity(text)
                        subprocess.run([*LAUNCH, "probe", str(idx)], check=True)
                    except (ValueError, RuntimeError, subprocess.CalledProcessError):
                        stop(idx)
                        continue
                    slot["capacity"] = profile.concurrency([size])[0]
                    event("ready", replica=idx, cache=size, capacity=slot["capacity"])
                for idx, slot in list(slots.items()):
                    active = sum(s == "worker" and k == idx for _, s, k in inflight.values())
                    if not active and not pending:
                        stop(idx)
                        continue
                    for _ in range(slot["capacity"] - active):
                        if not pending:
                            break
                        prior = pending.pop(0)
                        task = prior["task"]
                        entry = dict(
                            original=prior, replica=idx, card=slot["card"], time=time.time()
                        )
                        write(WORK / "admitted" / (task + ".json"), entry)
                        admitted[task] = entry
                        event("starting", task=task, replica=idx)
                        inflight[workers.submit(invoke, task, "worker")] = (task, "worker", idx)
                if (
                    not pending
                    and not inflight
                    and (
                        (PARENT.parent / "summary.json").exists()
                        or all((PARENT / t / "generation-status.json").exists() for t in candidates)
                    )
                ):
                    break
                if (
                    pending
                    and len(slots) < 2
                    and len(tried) < 4
                    and (not slots or all(s["capacity"] for s in slots.values()))
                ):
                    parent = active_parent()
                    excluded = parent | {s["card"] for s in slots.values()} | tried
                    cards = [c for c in queue.sample(True) if c not in excluded]
                    if (
                        len(parent) + len(slots) < 4
                        and cards
                        and queue.host_ok(len(parent) + len(slots) + 1)
                    ):
                        idx = len(tried)
                        card = cards[0]
                        unit, ident = start(idx, card)
                        tried.add(card)
                        slots[idx] = dict(
                            card=card, unit=unit, identity=ident, capacity=0, start=time.monotonic()
                        )
                        event("loading", card=card, replica=idx, parent_cards=sorted(parent))
                time.sleep(12)
    finally:
        for idx in list(slots):
            stop(idx)
    write(WORK / "summary.json", dict(admitted=admitted, results=results))
    event("finished", results=results)


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["run"]:
        WORK.mkdir(exist_ok=True)
        with (WORK / "launch.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            schedule()
    elif sys.argv[1] == "serve":
        import serve_local_v318

        profile.FRACTIONS[VERSION] = profile.FRACTIONS["v333r1"]
        serve_local_v318.main("Q", sys.argv[2], VERSION, sys.argv[3], "shared")
