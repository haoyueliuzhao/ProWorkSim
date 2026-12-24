"""S/F/D repeat after the C/D repeat."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_v358r2 import main  # noqa: E402

if __name__ == "__main__":
    main("b", Path(__file__).resolve(), *sys.argv[1:])
