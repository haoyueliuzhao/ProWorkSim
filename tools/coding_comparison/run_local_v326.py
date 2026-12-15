"""Run the preregistered two-by-two worker experiment under a fixed organization."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v323 import configure, main


def fixed(run):
    p = run.protocol()
    for key in ["replicas_per_model", "task_replica"]:
        p.pop(key)
    return p


if __name__ == "__main__":
    if sys.argv[1] in ("freeze", "verify"):
        run = configure("v326")
        path = run.ART / "preregistration.json"
        if sys.argv[1] == "freeze":
            run.old.freeze_file(path, fixed(run))
        elif run.old.read(path) != fixed(run):
            raise ValueError("Changed after preregistration")
    else:
        main("v326")
