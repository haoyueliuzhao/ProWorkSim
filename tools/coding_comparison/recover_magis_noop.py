"""One independent generation per confirmed no-edit adapter failure, shared original cash cap."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import subprocess
from run_verified25 import ROOT, RUN, episode
from verified25_provider import CAP

REV = "r3-noop-recovery"
TASKS = ("django__django-11138", "pylint-dev__pylint-4661")


def run(iid, revision=REV, cap=CAP):
    dst = RUN / "generation" / revision / "MAGIS" / iid
    if not dst.exists():
        episode(iid, "MAGIS", revision, cap_nanoyuan=cap)
    if (dst / "prediction.json").is_file() and not (
        RUN / "scores" / revision / "MAGIS" / iid
    ).exists():
        subprocess.run(
            [
                ROOT / ".venv/bin/python",
                ROOT / "tools/run_offline_scorer_v096.py",
                Path(__file__).with_name("score_verified25.py"),
                iid,
                "MAGIS",
                revision,
            ],
            check=True,
        )


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        if sys.argv[1:] == ["--remaining"]:
            authority = json.loads(
                (
                    ROOT / "artifacts/coding-baselines-25-20261130/closeout25-authority.json"
                ).read_bytes()
            )
            tasks = authority["balance_amendment"]["magis_tasks"]
            jobs = [
                pool.submit(run, iid, "r3-remaining-recovery", authority["cap_nanoyuan"])
                for iid in tasks
            ]
            for job in jobs:
                job.result()
        elif not sys.argv[1:]:
            list(pool.map(run, TASKS))
        else:
            raise SystemExit("Unknown recovery scope")
