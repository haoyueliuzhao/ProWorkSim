"""Isolated native S dispatch. Stream the public input as the task user under a private umask."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import fcntl
import json
import os
import subprocess
import sys
import time

HERE = Path(__file__).resolve()
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
RUN = ROOT / "runs/local-v330r2"
GEN = RUN / "generation"
ARCHIVE = RUN / "before-input"
PLAN = ROOT / "artifacts/local-v330r2/protocol.json"
ARM = "Q-S"


def transfer(docker):
    def send(*args, **kwargs):
        if len(args) == 3 and args[0] == "cp" and str(args[2]).endswith(":/tmp/pws/task.json"):
            uid = args[2].split(":", 1)[0]
            src = Path(args[1])
            if src.name != "task.json" or not uid.startswith("pws-b25-"):
                raise ValueError("Unexpected task transfer")
            return docker(
                "exec",
                "-i",
                uid,
                "sh",
                "-c",
                "umask 077; cat > /tmp/pws/task.json",
                input=src.read_bytes(),
            )
        return docker(*args, **kwargs)

    return send


def read(path):
    return json.loads(path.read_bytes())


def before_input(d):
    result = read(d / "generation-status.json")
    return (
        result["instance_id"] == d.name
        and result["condition"] == ARM
        and result["framework"] == "OpenHands-Single"
        and result["status"] == "technical_unknown"
        and result["logical_tokens"] == 0
        and not (d / "local-calls.json").exists()
        and not (d / "episode/api").exists()
        and not (d / "prediction.json").exists()
        and "PermissionError: [Errno 13] Permission denied: '/tmp/pws/task.json'"
        in (d / "worker.log").read_text(errors="replace")
        and read(d / "status.json") == "technical_unknown: Worker exit 1"
    )


def worker(iid):
    import run_verified25 as native
    from run_local_v323 import configure

    # The caller is a fresh process. All original sources and the dispatch drift check stay intact.
    sys.argv[1:] = ["worker", iid, ARM]
    run = configure("v330r2")
    native.docker = transfer(native.docker)
    run.main()


def run_one(iid, needs_grade):
    d = GEN / ARM / iid
    if (GEN / "PAUSE").exists():
        return "paused"
    with (GEN / "logs" / ("input-r1-" + iid + ".log")).open("xb") as log:
        command = ["/usr/bin/python3", "tools/run_offline_scorer_v096.py"]
        env = dict(os.environ, TMPDIR=str(GEN / "scratch"))
        rc = subprocess.run(
            [*command, str(HERE), "worker", iid],
            cwd=ROOT,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        if rc.returncode:
            return "worker_exit_" + str(rc.returncode)
        status = read(d / "generation-status.json")["status"]
        if status == "closed" and needs_grade and not (d / "endpoints.json").exists():
            # The original queue already consumed this pre-model failure. No score exists for it.
            subprocess.run(
                [*command, str(HERE.with_name("run_local_v330r2.py")), "score", iid, ARM],
                cwd=ROOT,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=True,
            )
            return (
                "graded"
                if type(read(d / "endpoints.json")["code"]["resolved"]) is bool
                else "score_unknown"
            )
        return status


def dispatch():
    plan = read(PLAN)
    assert plan["version"] == "osa-local-v330r2" and not (GEN / "PAUSE").exists()
    ARCHIVE.mkdir(mode=0o700, exist_ok=True)
    with (ARCHIVE / "dispatch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        jobs = []
        for i in plan["pilot"]:
            d = GEN / ARM / i
            if (ARCHIVE / i).exists() or (GEN / "logs" / ("input-r1-" + i + ".log")).exists():
                continue
            if not d.exists():
                # Original coordinator explicitly joins separately started tasks by their folder.
                # Do not claim a worker already dispatched in its process pool.
                if (GEN / "logs" / ("worker-Q-S-" + i + ".log")).exists():
                    continue
                d.mkdir(mode=0o700)
                jobs.append((i, False))
            elif (d / "generation-status.json").exists() and before_input(d):
                if i + " Q-S technical_unknown" not in (RUN / "batch.log").read_text():
                    continue
                d.rename(ARCHIVE / i)
                d.mkdir(mode=0o700)
                jobs.append((i, True))
        print(time.time(), jobs, flush=True)
        with ThreadPoolExecutor(4) as pool:
            futures = {
                pool.submit(run_one, i, grade): i
                for i, grade in sorted(jobs, key=lambda j: not j[1])
            }
            for f in as_completed(futures):
                print(
                    time.time(),
                    futures[f],
                    repr(f.exception()) if f.exception() else f.result(),
                    flush=True,
                )


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["dispatch"]:
        dispatch()
    elif sys.argv[1] == "worker" and sys.argv[2] in read(PLAN)["pilot"]:
        worker(sys.argv[2])
    else:
        raise SystemExit("Expected dispatch or worker")
