"""Run only the ten interrupted cells using fresh workers, logs, and grading IDs."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack
from pathlib import Path
import fcntl
import json
import os
import sys
import subprocess
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import queue_local_v326 as q
import peer_trial_v326 as profile
from report_local_v318 import read

HERE = Path(__file__).resolve()


VERSION = "v330r1"
WORK = q.ROOT / "runs/local-v330r1"
ART = q.ROOT / "artifacts/local-v330r1"
GEN = WORK / "generation/osa-local-v330"
RUNNER = HERE.with_name("run_local_v330r1.py")
EXEC = [*q.LAUNCH, str(RUNNER)]
profile.FRACTIONS[VERSION] = profile.FRACTIONS["v330"]


def save(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, indent=2)


def dispatch(jobs, replica, lanes):
    def invoke(action, job):
        i, a = job["task"], job["arm"]
        base = GEN / a / i
        if (GEN / "PAUSE").exists() and action == "worker":
            return "paused"
        with (GEN / "logs" / f"{action}-{a}-{i}.log").open("xb") as f:
            result = subprocess.run(
                [*EXEC, action, i, a],
                stdout=f,
                stderr=subprocess.STDOUT,
                env=dict(os.environ, TMPDIR=str(GEN / "scratch")),
            )
        if result.returncode:
            return f"{action}_exit_{result.returncode}"
        if action == "worker":
            return read(base / "generation-status.json", {}).get("status", "no_receipt")
        end = read(base / "endpoints.json", {})
        return (
            "graded"
            if all(type(end.get(k, {}).get("resolved")) is bool for k in ["code", "delivery"])
            else "score_unknown"
        )

    def collect(work):
        for f in as_completed(work):
            job = work[f]
            try:
                status = f.result()
            except Exception as exc:
                status = repr(exc)
            q.phase(status, task=job["task"], arm=job["arm"])
            yield job, status

    with ExitStack() as stack:
        pools = [stack.enter_context(ThreadPoolExecutor(n)) for n in lanes]
        graders = stack.enter_context(ThreadPoolExecutor(2))
        pending = {}
        results = {}
        work = {pools[replica[j["task"]]].submit(invoke, "worker", j): j for j in jobs}
        for j, status in collect(work):
            results[j["arm"] + "/" + j["task"]] = status
            if status == "closed":
                pending[graders.submit(invoke, "score", j)] = j
        for j, status in collect(pending):
            results[j["arm"] + "/" + j["task"]] = status
        save(WORK / "summary.json", results)
        q.phase("closed", graded=sum(v == "graded" for v in results.values()))


def coordinate():
    q.WORK = WORK
    q.GEN = GEN
    q.VERSION = "v330"
    os.umask(0o077)
    for name in ("logs", "scratch"):
        (GEN / name).mkdir(parents=True, exist_ok=True)
    with (WORK / "launch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if any(GEN.glob("*/*/started.json")) or (WORK / "deployment.json").exists():
            raise RuntimeError("Already started")
        subprocess.run([*EXEC, "verify"], check=True)
        old = read(ART.with_name("local-v330") / "protocol.json")
        protected = {
            int(json.loads(p.read_bytes())["gpu"])
            for p in WORK.with_name("local-v330").glob("runtime-Q-*/launch.json")
        }
        jobs = read(ART / "plan.json")["jobs"]
        assert old["gpu_memory_fraction"] == profile.FRACTIONS[VERSION]
        services = {}
        cards = []
        try:
            while not cards and not (GEN / "PAUSE").exists():
                for card in q.sample(True):
                    if card in protected or not q.host_ok(len(cards) + 1):
                        continue
                    if card not in q.sample(True):
                        continue
                    unit = f"proworksim-{VERSION}-q{len(cards)}.service"
                    services[unit] = q.unit_start(
                        unit,
                        [*q.LAUNCH, str(HERE), "serve", str(card), str(len(cards))],
                        600,
                        48,
                        28800,
                    )
                    cards.append(card)
                    if len(cards) == 2:
                        break
                if not cards:
                    time.sleep(30)
            if not cards:
                return
            q.phase("loading", cards=cards)
            logs = [WORK / f"runtime-Q-{i}" / "service.log" for i in range(len(cards))]
            for _ in range(180):
                if any(q.invocation(u) != uid for u, uid in services.items()):
                    raise RuntimeError("Replica stopped")
                if all(
                    p.exists() and "Application startup complete" in p.read_text(errors="replace")
                    for p in logs
                ):
                    break
                time.sleep(4)
            else:
                raise RuntimeError("Warm-up timeout")
            sizes = [profile.cache_capacity(p.read_text(errors="replace")) for p in logs]
            lanes = profile.concurrency(sizes)
            subprocess.run([*EXEC, "probe", str(len(cards))], check=True)
            replica = {j["task"]: old["task_replica"][j["task"]] % len(cards) for j in jobs}
            save(
                WORK / "deployment.json",
                dict(cards=cards, replica=replica, lanes=lanes, cache=sizes),
            )
            q.phase("running", cards=cards, lanes=lanes)
            dispatch(jobs, replica, lanes)
        finally:
            for u, uid in services.items():
                if q.invocation(u) == uid:
                    subprocess.run(["systemctl", "--user", "stop", u], check=False)


if __name__ == "__main__":
    if sys.argv[1:] == ["run"]:
        coordinate()
    elif sys.argv[1] == "serve":
        import serve_local_v318

        serve_local_v318.main("Q", sys.argv[2], VERSION, sys.argv[3], "shared")
    else:
        raise ValueError("Bad action")
