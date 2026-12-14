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

ROOT = Path(__file__).resolve().parents[2]
VERSION = "v319" if __name__ == "__main__" and sys.argv[1:] == ["v319"] else "v318"
GEN = ROOT / ("runs/coding-baselines-25-20261130/generation/osa-local-" + VERSION)
ART = ROOT / ("artifacts/local-" + VERSION)
P = json.loads((ART / "protocol.json").read_bytes())
PAUSE = GEN / "PAUSE"
SERVICES = ["proworksim-" + VERSION + "-" + m + ".service" for m in "gq"]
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


def invoke(command, i, g):
    with (GEN / "logs" / f"{command}-{g}-{i}.log").open("ab") as log:
        cmd = ["/usr/bin/python3", "tools/run_offline_scorer_v096.py", str(RUNNER), command, i, g]
        return subprocess.run(
            cmd,
            env={**os.environ, "TMPDIR": str(GEN / "scratch")},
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
    return (
        "graded"
        if all(type(end[k]["resolved"]) is bool for k in ("code", "delivery"))
        else "score_unknown"
    )


def dispatch():
    (GEN / "scratch").mkdir(exist_ok=True)
    with (
        ThreadPoolExecutor(4) as granite,
        ThreadPoolExecutor(4) as qwen,
        ThreadPoolExecutor(2) as graders,
    ):
        for n, arms in enumerate(P["stages"]):
            # At each transition, admit the first complete pair before scaling up.
            # Single-worker canaries already dispatched may proceed concurrently.
            pending = []
            failed = []
            for tasks in [P["pilot"]] if n == 0 else [P["pilot"][:1], P["pilot"][1:]]:
                jobs = {
                    ({"G": granite, "Q": qwen}[P["routes"][a][1]]).submit(generate, i, a): (i, a)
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
                if PAUSE.exists() or (len(tasks) == 1 and failed):
                    break
            for i, a, f in pending:
                try:
                    result = f.result()
                except Exception as exc:
                    result = repr(exc)
                print(i, a, result, flush=True)
                if result != "graded":
                    failed.append((i, a, result))
            if failed or PAUSE.exists():
                raise RuntimeError(f"Stage {n} not fully calibrated: {failed}")


def main():
    os.umask(0o077)
    with (GEN / "batch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ids = {u: service_id(u) for u in SERVICES}
        if not all(ids.values()):
            raise RuntimeError("Start the two local services first")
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
