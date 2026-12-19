"""Validate coding surface r6 online using the locked eight-task dynamic panel."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_local_v331 import launch

if __name__ == "__main__":
    launch("v333r4")
