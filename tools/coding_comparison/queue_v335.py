"""One private scheduler. Each free KV lane takes an unstarted task. Grading is asynchronous."""
# ruff: noqa: E402 -- bootstrap the isolated project interpreter.

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import json
import os
import subprocess
import sys
import time
import threading
from pathlib import Path

SELF = Path(__file__).resolve()
sys.path.insert(0, str(SELF.parent))
import queue_local_v326 as q
import peer_trial_v326 as profile
from run_local_v335 import HERE, WORK, folder, invoke, verify, read, ART

NAME = "v335"
STOP = WORK / "generation/PAUSE"
lock = threading.Lock()


def log(event, **kw):
    with (WORK / "events.jsonl").open("a") as f:
        f.write(json.dumps(dict(time=time.time(), event=event, **kw)) + "\n")


def previous():
    active = set()
    for i in read(ART.with_name("local-v333r5") / "protocol.json")["physical_slots"]:
        if (
            subprocess.run(
                ["systemctl", "--user", "is-active", "--quiet", f"proworksim-v333r5-q{i}.service"]
            ).returncode
            == 0
        ):
            active.add(
                int(read(WORK.with_name("local-v333r5") / f"runtime-Q-{i}/launch.json")["gpu"])
            )
    return active


def serve():
    import serve_local_v318

    profile.WORK = WORK
    profile.FRACTIONS[NAME] = 0.50
    serve_local_v318.main("Q", sys.argv[2], NAME, sys.argv[3], "shared")


def alive(pair):
    return bool(pair[1]) and q.invocation(pair[0]) == pair[1]


def release(unit):
    if alive(unit):
        subprocess.run(["systemctl", "--user", "stop", unit[0]], check=True)
        log("released", unit=unit[0])


def acquire(units):
    q.VERSION = "v333r5"  # Same public CPU/RAM and disk headroom policy.
    q.WORK = WORK
    deadline = time.time() + 86400
    while not units and not STOP.exists() and time.time() < deadline:
        held = previous()
        for card in q.sample(True):
            if card in held or len(held) + len(units) >= 4:
                continue
            if not q.host_ok(len(held) + len(units) + 1):
                break
            i = len(units)
            name = f"proworksim-v335-q{i}.service"
            uid = q.unit_start(
                name, [*q.LAUNCH, str(SELF), "serve", str(card), str(i)], 600, 48, 172800
            )
            units[i] = (name, uid)
            log("warming", slot=i, card=card, unit=name, identity=uid)
        if not units:
            time.sleep(30)
    slots = {}
    for _ in range(240):
        waiting = False
        for i, u in units.items():
            if i in slots or not alive(u):
                continue
            p = WORK / f"runtime-Q-{i}/service.log"
            text = p.read_text(errors="replace") if p.exists() else ""
            if "Application startup complete" not in text:
                waiting = True
                continue
            try:
                size = profile.cache_capacity(text)
                slots[i] = profile.concurrency([size])[0]
                log("loaded", slot=i, kv=size, lanes=slots[i])
            except RuntimeError as e:
                log("unavailable", slot=i, reason=str(e))
                release(u)
        if not waiting or STOP.exists():
            break
        time.sleep(4)

    def probe(i):
        with (WORK / f"probe-{i}.log").open("ab") as f:
            return subprocess.run(
                [*q.LAUNCH, str(HERE), "probe", str(i)], stdout=f, stderr=f
            ).returncode

    with ThreadPoolExecutor(4) as pool:
        for i, rc in zip(list(slots), pool.map(probe, list(slots))):
            if rc:
                log("probe_error", slot=i)
                release(units[i])
                del slots[i]
    if not slots:
        raise RuntimeError("No qualified Qwen replica")
    log("admitted", slots=slots)
    return slots


def initialize():
    for seed in [318, 319]:
        gen = folder(seed)
        for d in [gen, gen.parents[1] / "scores" / gen.name]:
            target = WORK / (d.parent.name + ("" if seed == 318 else "-319"))
            target.mkdir(mode=0o700, exist_ok=True)
            if not d.is_symlink():
                d.symlink_to(target, target_is_directory=True)
            assert d.resolve() == target
        for key in ("scratch", "logs"):
            (gen / key).mkdir(exist_ok=True)


def batch(plan, units, lanes):
    jobs = [
        (i, arm, seed)
        for seed, ids in [(318, plan["primary"]), (319, plan["secondary"])]
        for i in ids
        for arm in ("Q-I", "Q-S", "Q-K", "Q-D")
    ]
    pending = jobs.copy()
    grades = []
    results = {}

    def grade(i, a, s, slot):
        key = f"{s}/{a}/{i}"
        try:
            path = folder(s) / a / i / "endpoints.json"
            if not path.exists():
                invoke("score", i, a, s, slot)
            end = read(path)
            log(
                "graded",
                job=key,
                passed=end["code"]["resolved"],
                delivery=end["delivery"]["resolved"],
            )
            return end["code"]["resolved"]
        except Exception as exc:
            log("grade_error", job=key, error=repr(exc)[:250])

    def lane(slot):
        while not STOP.exists() and alive(units[slot]):
            with lock:
                if not pending:
                    return
                eligible = next(
                    (
                        j
                        for j in pending
                        if j[1] != "Q-D"
                        or (folder(j[2]) / "openings/Q" / j[0] / "seed.json").is_file()
                    ),
                    None,
                )
                if not eligible and all((s, i) in results for i, a, s in pending):
                    return
                if eligible:
                    pending.remove(eligible)
            if not eligible:
                time.sleep(6)
                continue
            i, a, s = eligible
            key = f"{s}/{a}/{i}"
            path = folder(s) / a / i
            try:
                while not q.host_ok(len(lanes)) and not STOP.exists():
                    time.sleep(15)
                if STOP.exists():
                    return
                if not path.exists():
                    log("dispatch", job=key, slot=slot)
                    invoke("worker", i, a, s, slot)
                entry = read(path / "generation-status.json")
                log(
                    "generation",
                    job=key,
                    status=entry["status"],
                    tokens=entry.get("logical_tokens"),
                    error=str(entry.get("error"))[:260],
                )
                if entry["status"] == "closed":
                    with lock:
                        grades.append(pool.submit(grade, i, a, s, slot))
            except Exception as exc:
                log("worker_error", job=key, error=repr(exc)[:250])
            finally:
                if a == "Q-I":
                    with lock:
                        results[s, i] = True

    def replica(i):
        try:
            with ThreadPoolExecutor(lanes[i]) as workers:
                futures = [workers.submit(lane, i) for _ in range(lanes[i])]
                for f in as_completed(futures):
                    f.result()
        finally:
            release(units[i])

    with ThreadPoolExecutor(2) as pool, ThreadPoolExecutor(len(lanes)) as replicas:
        for f in as_completed([replicas.submit(replica, i) for i in lanes]):
            f.result()
        for f in as_completed(grades):
            f.result()
    log("finished", unstarted=pending, graded=sum(type(f.result()) is bool for f in grades))
    subprocess.run([sys.executable, str(SELF.with_name("audit_v335.py"))], check=True)


def main():
    os.umask(0o077)
    if os.getuid() == 0:
        raise RuntimeError("Ordinary user required")
    if sys.argv[1:] and sys.argv[1] == "serve":
        return serve()
    if sys.argv[1:] == ["launch"]:
        print(
            q.unit_start(
                "proworksim-v335-queue.service",
                ["/usr/bin/python3", str(SELF), "run"],
                2200,
                96,
                172800,
            )
        )
        return
    assert sys.argv[1:] == ["run"]
    with (WORK / "batch.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        plan = verify()
        initialize()
        if any((WORK / "generation").glob("Q-?/*/started.json")):
            raise RuntimeError("Preserve started attempts")
        units = {}
        try:
            lanes = acquire(units)
            batch(plan, units, lanes)
        finally:
            for u in units.values():
                if alive(u):
                    release(u)


if __name__ == "__main__":
    main()
