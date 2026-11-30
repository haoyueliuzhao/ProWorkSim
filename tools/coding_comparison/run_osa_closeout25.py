"""Independent fresh 25-task OSA evaluation with version-aware late-budget guidance."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import json
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_verified25_osa import PLAN, ROOT, RUN, generate

VERSION = "osa-closeout25-v1"
ARM = "OSA-closeout"
AUTH = ROOT / "artifacts/coding-baselines-25-20261130/closeout25-authority.json"
LOADER = [ROOT / ".venv/bin/python", ROOT / "tools/run_offline_scorer_v096.py"]


def worker(row):
    root = RUN / "generation" / VERSION / ARM / row["instance_id"]
    root.mkdir(parents=True, exist_ok=True)
    if not (root / "episode").exists():
        with (root / "launcher.log").open("ab") as log:
            subprocess.run(
                [*LOADER, __file__, row["instance_id"]], check=True, stdout=log, stderr=log
            )
    return row["instance_id"]


def grade(iid):
    for label in (ARM, ARM + "-delivery"):
        candidate = RUN / "generation" / VERSION / label / iid / "prediction.json"
        if candidate.exists() and not (RUN / "scores" / VERSION / label / iid).exists():
            subprocess.run([*LOADER, HERE / "score_verified25.py", iid, label, VERSION], check=True)


def main():
    auth = json.loads(AUTH.read_bytes())
    rows = json.loads(PLAN.read_bytes())["rows"]
    if [r["instance_id"] for r in rows] != auth["tasks"] or len(set(auth["tasks"])) != 25:
        raise ValueError("Unexpected task panel")
    if len(sys.argv) == 2:
        from proworksim.software_osa_closeout import CloseoutExecution

        row = next(r for r in rows if r["instance_id"] == sys.argv[1])
        generate(
            row,
            version=VERSION,
            method=ARM,
            execution=CloseoutExecution,
            cap_nanoyuan=auth["cap_nanoyuan"],
        )
        return
    root = RUN / "generation" / VERSION
    root.mkdir(exist_ok=True, parents=True)
    with (root / "coordinator.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if auth["wait_for_pilot"]:
            pilot = json.loads((AUTH.parent / "work-view-pairs.json").read_bytes())
            while any(
                not (
                    RUN / "generation/work-view-pilot-v1" / arm / iid / "episode/result.json"
                ).exists()
                for iid in pilot["tasks"]
                for arm in pilot["conditions"]
            ):
                time.sleep(30)
        with ThreadPoolExecutor(6) as workers, ThreadPoolExecutor(2) as graders:
            futures = {workers.submit(worker, row): row["instance_id"] for row in rows}
            scores = {}
            for job in as_completed(futures):
                try:
                    iid = job.result()
                    scores[graders.submit(grade, iid)] = iid
                except Exception as exc:
                    print(futures[job], repr(exc), flush=True)
            for job in as_completed(scores):
                try:
                    job.result()
                except Exception as exc:
                    print(scores[job], repr(exc), flush=True)


if __name__ == "__main__":
    main()
