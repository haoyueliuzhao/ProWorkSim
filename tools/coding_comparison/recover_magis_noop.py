"""One independent generation per confirmed no-edit adapter failure, shared original cash cap."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
from run_verified25 import ROOT, RUN, episode

REV = "r3-noop-recovery"
TASKS = ("django__django-11138", "pylint-dev__pylint-4661")


def run(iid):
    dst = RUN / "generation" / REV / "MAGIS" / iid
    if not dst.exists():
        episode(iid, "MAGIS", REV)
    if (dst / "prediction.json").is_file() and not (RUN / "scores" / REV / "MAGIS" / iid).exists():
        subprocess.run(
            [
                ROOT / ".venv/bin/python",
                ROOT / "tools/run_offline_scorer_v096.py",
                Path(__file__).with_name("score_verified25.py"),
                iid,
                "MAGIS",
                REV,
            ],
            check=True,
        )


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(run, TASKS))
