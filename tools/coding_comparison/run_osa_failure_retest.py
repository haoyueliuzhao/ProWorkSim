"""Fresh optimized OSA runs on the frozen official code failures of the 25-task panel."""

from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_osa_coverage_pair import CAP, LOADER, PLAN, ROOT, RUN, SPEC, SharedMeter, generate

VERSION = "osa-coverage-fail12-v1"
ARM = "coverage"
OUT = RUN / "generation" / VERSION
AUDIT = ROOT / "artifacts/coding-baselines-25-20261130/osa-closeout25-final-audit.json"


def tasks():
    by_id = {r["instance_id"]: r for r in json.loads(PLAN.read_bytes())["rows"]}
    ids = [r["instance"] for r in json.loads(AUDIT.read_bytes())["rows"] if r["code"] is False]
    if len(set(ids)) != len(ids) or len(ids) != 12:
        raise ValueError("Historical failure panel changed")
    return {i: by_id[i] for i in ids}


def run_one(row):
    from proworksim import software_osa_coverage as policy
    from proworksim.software_osa_delivery_ready import DeliveryReadyExecution

    observer = policy.PairObserver(None, ARM, json.loads(SPEC.read_bytes())["stall_gap"])
    meter = SharedMeter(row["instance_id"], row["index"], version=VERSION, method=ARM, cap_nanoyuan=CAP)
    generate(row, version=VERSION, method=ARM, execution=DeliveryReadyExecution,
             experiment=SimpleNamespace(policy=policy, meter=meter, observer=observer,
                                        common=False, prefix_limit=0))


def launch(iid):
    root = OUT / ARM / iid
    root.mkdir(exist_ok=True, parents=True)
    if not (root / "episode").exists():
        with (root / "launch.log").open("ab") as log:
            subprocess.run([*LOADER, __file__, iid], stdout=log, stderr=log, check=True)
    if not (root / "prediction.json").is_file():
        raise RuntimeError("Missing locked prediction; inspect archived run")


def grade(iid):
    for method in (ARM, ARM + "-delivery"):
        dst = RUN / "scores" / VERSION / method / iid
        if not dst.exists():
            subprocess.run([*LOADER, HERE / "score_verified25.py", iid, method, VERSION], check=True)
        if type(json.loads((dst / "score.json").read_bytes())["resolved"]) is not bool:
            raise RuntimeError(f"Indeterminate {method} score")


def main():
    rows = tasks()
    if len(sys.argv) == 2:
        run_one(rows[sys.argv[1]])
        return
    tmp = OUT / "tmp"
    tmp.mkdir(exist_ok=True, parents=True)
    os.environ["TMPDIR"] = str(tmp)
    with (OUT / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with ThreadPoolExecutor(3) as workers, ThreadPoolExecutor(1) as grader:
            jobs = {workers.submit(launch, iid): iid for iid in rows}
            scores = {}
            for job in as_completed(jobs):
                iid = jobs[job]
                try:
                    job.result()
                    scores[grader.submit(grade, iid)] = iid
                except Exception as error:
                    print(iid, repr(error), flush=True)
            for job in as_completed(scores):
                try:
                    job.result()
                except Exception as error:
                    print(scores[job], repr(error), flush=True)


if __name__ == "__main__":
    main()
