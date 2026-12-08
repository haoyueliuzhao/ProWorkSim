"""Execute v305 FeatureBench environment revision 2."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_featurebench_repair_v305 import run

if __name__ == "__main__":
    run(2, __file__)
