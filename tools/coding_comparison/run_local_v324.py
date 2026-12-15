"""Use v324 handoff controls on the same public tasks with a fresh run identity."""

import sys
from pathlib import Path

# The isolated scorer uses Python -P, which omits the entry script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v323 import main

if __name__ == "__main__":
    main("v324")
