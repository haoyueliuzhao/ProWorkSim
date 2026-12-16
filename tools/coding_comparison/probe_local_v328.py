"""Run two isolated, model-free SDK restores per preselected point."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
from run_local_v328 import ARMS, ROWS, WORK, ROOT


def probe(pair):
    task, arm = pair
    target = WORK / "dry" / label
    target.mkdir(parents=True, exist_ok=True)
    with (target / (task + "-" + arm + ".log")).open("xb") as log:
        status = subprocess.run(
            [
                "/usr/bin/python3",
                "tools/run_offline_scorer_v096.py",
                str(Path(__file__).with_name("run_local_v328.py")),
                "probe",
                task,
                arm,
                label,
            ],
            cwd=ROOT,
            stdout=log,
            stderr=log,
        ).returncode
    print(task, arm, status, flush=True)
    return status


if __name__ == "__main__":
    label = sys.argv[1]
    assert label.isalnum()
    with ThreadPoolExecutor(6) as queue:
        results = list(
            queue.map(
                probe, [(t, a) for t in ROWS for a in ARMS if not sys.argv[2:] or t in sys.argv[2:]]
            )
        )
    sys.exit(int(any(results)))
