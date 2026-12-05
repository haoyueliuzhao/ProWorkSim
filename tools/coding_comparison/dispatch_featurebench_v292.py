"""Bounded task queue. Only never-billed startup failures can be retried automatically."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from featurebench_observation_v292 import ROOT, RUN, DEST, PLAN, read, save
from run_offline_scorer_v096 import launch_spec


def billed(plan, task):
    with sqlite3.connect(
        f"file:{ROOT / plan['opening_account']['ledger']}?mode=ro", uri=True
    ) as db:
        return db.execute(
            "select count(*) from calls where arm='v292-worker' and task=?", (task,)
        ).fetchone()[0]


def run(indices):
    p = read(PLAN)
    logs = RUN / "logs"
    logs.mkdir(exist_ok=True, parents=True)
    if not (DEST / "zero-api-control.json").exists():
        raise ValueError("Real public-test control not complete")

    def one(i):
        row = p["rows"][i]
        file = DEST / "receipts" / f"{i}.json"
        wd = RUN / "workers" / str(i)
        with (logs / (str(i) + ".lock")).open("a") as ln:
            fcntl.flock(ln, fcntl.LOCK_EX)
            if file.exists() and read(file)["status"] != "technical_unknown":
                return "existing"
            if wd.exists():
                if billed(p, row["instance_id"]):
                    return "already_dispatched"
                if not file.exists():
                    return "unreconciled"
                # Preserve setup failures; resume only when the actual source has been repaired.
                rev = str(int(time.time_ns()))
                wd.rename(wd.with_name(f"{i}-setup-{rev}"))
                hist = DEST / "pre-api-failures"
                hist.mkdir(exist_ok=True)
                file.rename(hist / f"{i}-{rev}.json")
            with sqlite3.connect(
                f"file:{ROOT / p['opening_account']['ledger']}?mode=ro", uri=True
            ) as db:
                paid = db.execute(
                    "select coalesce(sum(amount),0) from calls where status='settled'"
                ).fetchone()[0]
            if paid >= p["prefix_ceiling"]:
                save(
                    file,
                    dict(
                        index=i,
                        instance=row["instance_id"],
                        repo=row["repo"],
                        status="cash_not_started",
                        windows=[],
                        main=None,
                    ),
                )
                return "cash_not_started"
            if shutil.disk_usage(RUN).free < 100 * 2**30:
                return "disk_not_admitted"
            with (logs / f"{i}.log").open("ab") as f:
                args, env = launch_spec(
                    ["tools/coding_comparison/run_featurebench_prefix_v292.py", "worker", str(i)]
                )
                res = subprocess.run(args, env=env, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT)
            return read(file)["status"] if file.exists() else f"process-{res.returncode}"

    with ThreadPoolExecutor(max_workers=4) as pool:
        future = {pool.submit(one, i): i for i in indices}
        for f in as_completed(future):
            try:
                status = f.result()
            except Exception as e:
                status = repr(e)
            print(future[f], status, flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("indices", nargs="*", type=int)
    a = cli.parse_args()
    run(a.indices or list(range(len(read(PLAN)["rows"]))))
