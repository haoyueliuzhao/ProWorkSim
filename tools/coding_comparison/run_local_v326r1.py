"""Same approved task panel. Independent generation, scoring and trial identity."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from peer_trial_v326 import VERSION
from run_local_v323 import configure, main
from run_local_v326 import fixed

if __name__ == "__main__":
    if sys.argv[1] in ("freeze", "verify"):
        run = configure(VERSION)
        path = run.ART / "preregistration.json"
        protocol = fixed(run)
        if sys.argv[1] == "freeze":
            path.parent.mkdir(exist_ok=True)
            run.old.freeze_file(path, protocol)
        elif run.old.read(path) != protocol:
            raise ValueError("Changed after preregistration")
    else:
        main(VERSION)
