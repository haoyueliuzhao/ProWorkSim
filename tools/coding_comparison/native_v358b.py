"""Independent S/F/D phase after interface evaluation."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from native_v358 import main  # noqa:E402

if __name__ == "__main__":
    main("b", HERE, *sys.argv[1:])
