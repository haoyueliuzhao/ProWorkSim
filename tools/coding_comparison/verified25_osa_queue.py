"""Drain existing OSA work and assign untouched rows to independent generation/scoring pools."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import json
from pathlib import Path
import subprocess
import time

from verified25_provider import RUN, ROOT
from run_verified25_retest import score

QUEUE = RUN / "osa-async-r3"
HANDOFF = QUEUE / "handoff.json"
METHOD = "OSA-P2.2"
GEN = RUN / "generation/r3"
WORKER = Path(__file__).with_name("run_verified25_osa.py")


def assign(rows):
    if not HANDOFF.exists():
        indices = [r["index"] for r in rows if not (GEN / METHOD / r["instance_id"]).exists()]
        temp = HANDOFF.with_suffix(".tmp")
        temp.write_text(
            json.dumps(dict(indices=indices, started=time.time(), generation=6, scoring=2))
        )
        temp.replace(HANDOFF)
    return json.loads(HANDOFF.read_text())["indices"]


def generate(row):
    iid = row["instance_id"]
    base = GEN / METHOD / iid
    base.mkdir(parents=True, exist_ok=True)
    if (base / "episode").exists() and not (base / "episode/result.json").is_file():
        raise RuntimeError("Existing episode needs reconciliation before generation")
    if (
        not (base / "status.json").is_file()
        or not (GEN / (METHOD + "-delivery") / iid / "status.json").is_file()
    ):
        with (base / "launcher.log").open("ab") as log:
            subprocess.run(
                [
                    ROOT / ".venv/bin/python",
                    ROOT / "tools/run_offline_scorer_v096.py",
                    WORKER,
                    "--assigned",
                    str(row["index"]),
                ],
                check=True,
                stdout=log,
                stderr=log,
            )
    return [GEN / label / iid / "prediction.json" for label in (METHOD, METHOD + "-delivery")]


def run_queue(rows):
    QUEUE.mkdir(exist_ok=True)
    with (QUEUE / "coordinator.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        indices = assign(rows)
        with ThreadPoolExecutor(6) as workers, ThreadPoolExecutor(2) as graders:
            jobs = {
                workers.submit(generate, r): r["instance_id"] for r in rows if r["index"] in indices
            }
            scores = {}
            for job in as_completed(jobs):
                try:
                    for pred in job.result():
                        if pred.is_file():
                            scores[graders.submit(score, pred)] = pred
                except Exception as exc:
                    print(jobs[job], repr(exc), flush=True)
            for job in as_completed(scores):
                try:
                    job.result()
                except Exception as exc:
                    print(scores[job], repr(exc), flush=True)
