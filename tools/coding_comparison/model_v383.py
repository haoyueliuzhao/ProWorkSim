"""Run only the paired local decision and writer validation."""

from pathlib import Path
import sys
HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from model_v382 import main

if __name__ == "__main__":
    if sys.argv[1:] == ["probe"]:
        print("paired loader ready")
    else:
        main(*sys.argv[1:], entry=HERE)
