"""User coordinator for the two local services. No provider credentials or HTTP clients."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import sys
from contextlib import ExitStack

ROOT = Path(__file__).resolve().parents[2]
VERSION = "v318"
if __name__ == "__main__" and sys.argv[1:]:
    if sys.argv[1:] not in (
        ["v319"],
        ["v320"],
        ["v321"],
        ["v323"],
        ["v324"],
        ["v326"],
        ["v326r1"],
        ["v327"],
        ["v328"],
        ["v328r2"],["v330"], ["v330r2"], ["v331"], ["v333"], ["v333r1"], ["v333r3"], ["v333r4"], ["v333r5"],
    ):
        raise SystemExit("Unknown batch")
    VERSION = sys.argv[1]
GEN = ROOT / ("runs/coding-baselines-25-20261130/generation/osa-local-" + VERSION)
ART = ROOT / ("artifacts/local-" + VERSION)
P = json.loads((ART / "protocol.json").read_bytes())
PAUSE = GEN / "PAUSE"
REPLICAS = P.get("replicas_per_model", 1)
SERVICES = [
    f"proworksim-{VERSION}-{m}{i if REPLICAS > 1 or VERSION in ('v323', 'v324', 'v326', 'v326r1', 'v327', 'v328', 'v328r2', 'v330', 'v330r2', 'v331', 'v333', 'v333r1') else ''}.service"
    for m in (
        "q" if VERSION in ("v323", "v324", "v326", "v326r1", "v327", "v328", "v328r2","v330", "v330r2","v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5") else "gq"
    )
    for i in range(REPLICAS)
]
if VERSION in ("v333r1", "v333r3", "v333r4", "v333r5"):
    from peer_trial_v326 import physical_slot
    SERVICES = [f"proworksim-{VERSION}-q{physical_slot(VERSION, i)}.service" for i in range(REPLICAS)]
RUNNER = Path(__file__).with_name("run_local_" + VERSION + ".py")


def service_id(unit):
    return subprocess.check_output(
        ["systemctl", "--user", "show", "-p", "InvocationID", "--value", unit], text=True
    ).strip()


def capacity():
    available = int(Path("/proc/meminfo").read_text().split("MemAvailable:")[1].split()[0])
    return (
        available > 96 * 1024**2
        and os.getloadavg()[0] < (os.cpu_count() or 1) * 0.90
        and shutil.disk_usage(GEN).free > 128 * 1024**3
        and shutil.disk_usage(ROOT).free > 12 * 1024**3
    )


def launch_env(scratch):
    # Nested scoring can be started by the bundled interpreter. Its PYTHONHOME
    # cannot be used to bootstrap the system interpreter in the next process.
    env = dict(os.environ, TMPDIR=str(scratch))
    for key in ("PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH", "VIRTUAL_ENV"):
        env.pop(key, None)
    return env


def invoke(command, i, g):
    with (GEN / "logs" / f"{command}-{g}-{i}.log").open("ab") as log:
        cmd = ["/usr/bin/python3", "tools/run_offline_scorer_v096.py", str(RUNNER), command, i, g]
        return subprocess.run(
            cmd,
            env=launch_env(GEN / "scratch"),
            cwd=ROOT,
            stdout=log,
            stderr=log,
        ).returncode


def generate(i, g):
    d = GEN / g / i
    receipt = d / "generation-status.json"
    if not d.exists():
        for _ in range(60):
            if PAUSE.exists():
                return "paused"
            if capacity():
                break
            time.sleep(10)
        else:
            return "resource_hold"
        invoke("worker", i, g)
    elif not receipt.exists():
        # A canary may have been launched separately. Do not restart it.
        for _ in range(2400):
            if receipt.exists():
                break
            time.sleep(10)
    return json.loads(receipt.read_bytes())["status"] if receipt.exists() else "incomplete"


def grade(i, g):
    dest = GEN / g / i / "endpoints.json"
    if not dest.exists():
        invoke("score", i, g)
    if not dest.exists():
        return "score_error"
    end = json.loads(dest.read_bytes())
    if end.get("framework")=="OpenHands-Single":
        return "graded" if type(end["code"]["resolved"]) is bool else "score_unknown"
    return (
        "graded"
        if all(type(end[k]["resolved"]) is bool for k in ("code", "delivery"))
        else "score_unknown"
    )


def dispatch():
    (GEN / "scratch").mkdir(exist_ok=True)
    with ExitStack() as stack:
        pools = {
            (model, replica): stack.enter_context(
                ThreadPoolExecutor(
                    P["workers_by_replica"][replica]
                    if "workers_by_replica" in P
                    else P.get("workers_per_replica", 4)
                )
            )
            for model in "GQ"
            for replica in range(REPLICAS)
        }
        graders = stack.enter_context(ThreadPoolExecutor(P.get("graders", 2)))
        for n, arms in enumerate(P["stages"]):
            pending = []
            failed = []
            # v321 already exercises both replica pairs in preflight.
            # Other tasks are independent and start as individual slots free up.
            for tasks in (
                [P["pilot"]]
                if n == 0
                or VERSION in ("v321", "v323", "v324", "v326", "v326r1", "v327", "v328", "v328r2","v330", "v330r2","v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5")
                else [P["pilot"][:REPLICAS], P["pilot"][REPLICAS:]]
            ):
                jobs = {
                    pools[P["routes"][a][1], P.get("task_replica", {}).get(i, 0)].submit(
                        generate, i, a
                    ): (i, a)
                    for i in tasks
                    for a in arms
                }
                for job in as_completed(jobs):
                    i, a = jobs[job]
                    try:
                        result = job.result()
                    except Exception as exc:
                        result = repr(exc)
                    print(i, a, result, flush=True)
                    if result == "closed":
                        pending.append((i, a, graders.submit(grade, i, a)))
                    else:
                        failed.append((i, a, result))
                if PAUSE.exists() or (
                    VERSION
                    not in ("v321", "v323", "v324", "v326", "v326r1", "v327", "v328", "v328r2","v330", "v330r2","v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5")
                    and len(tasks) == REPLICAS
                    and failed
                ):
                    break
            for i, a, f in pending:
                try:
                    result = f.result()
                except Exception as exc:
                    result = repr(exc)
                print(i, a, result, flush=True)
                if result != "graded":
                    failed.append((i, a, result))
            if (
                VERSION in ("v321", "v323", "v324", "v326", "v326r1", "v327", "v328", "v328r2","v330", "v330r2","v331", "v333", "v333r1", "v333r3", "v333r4", "v333r5")
                and failed
            ):
                with (GEN / "exceptions.jsonl").open("a") as stream:
                    for task, group, issue in failed:
                        stream.write(
                            json.dumps(dict(stage=n, task=task, group=group, issue=issue)) + "\n"
                        )
                if pending:  # Grading defects do not invalidate independent generation.
                    failed = []
            if failed or PAUSE.exists():
                raise RuntimeError(f"Stage {n} not fully calibrated: {failed}")


def main():
    os.umask(0o077)
    with (GEN / "batch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ids = {u: service_id(u) for u in SERVICES}
        if not all(ids.values()):
            raise RuntimeError("Start all local replicas first")
        try:
            dispatch()
        finally:
            for unit, identity in ids.items():
                try:
                    if identity == service_id(unit):
                        subprocess.run(["systemctl", "--user", "stop", unit], check=True)
                except subprocess.CalledProcessError as err:
                    print(err, flush=True)
            subprocess.run(
                [
                    "/usr/bin/python3",
                    str(RUNNER.with_name("report_local_v318.py")),
                    "save",
                    VERSION,
                ],
                cwd=ROOT,
                check=True,
            )


if __name__ == "__main__":
    main()
