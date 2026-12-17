"""Follow-up with a native OpenHands S and the corrected managed team interface."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v330 import configure, main, fixed

VERSION = "v330r2"

if __name__ == "__main__":
    if sys.argv[1] in ("freeze", "verify"):
        run = configure(VERSION)
        plan = fixed(run)
        path = run.ART / "preregistration.json"
        if sys.argv[1] == "freeze":
            run.ART.mkdir(exist_ok=True)
            run.old.freeze_file(path, plan)
        elif run.old.read(path) != plan:
            raise ValueError("Configuration drift")
    else:
        main(VERSION)
