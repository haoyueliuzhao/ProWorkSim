"""Three public strata; six pinned issues. Reuse v308's isolated environment checks."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v308 as previous

old, pilot, prior = previous.old, previous.pilot, previous.prior
V = "osa-factorial-v309"
DEST = previous.DEST.with_name(V)
GEN = previous.GEN.with_name(V)
PANEL = DEST / "panel.json"
PLAN = DEST / "protocol.json"
ARMS = list("ABCD")
TASKS = (
    "astropy__astropy-14096",
    "scikit-learn__scikit-learn-12973",
    "pydata__xarray-4094",
    "sphinx-doc__sphinx-8459",
    "pylint-dev__pylint-4604",
    "pytest-dev__pytest-7205",
)
QUOTES = (
    "random_attr",
    "two values",
    "A working roundtrip.",
    "def sphinx_doc",
    "should not be emitted",
    "python3 -bb -m pytest --setup-show",
)
STRATA = (
    ("competing explanations",) * 2 + ("cross-module or state",) * 2 + ("verification gaps",) * 2
)
if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        old.bind(
            previous.intake,
            GEN=GEN,
            DEST=DEST,
            V=V,
            PANEL=PANEL,
            TASKS=TASKS,
            QUOTES=QUOTES,
            STRATA=STRATA,
            ARMS=ARMS,
        )()
        old.bind(previous.prev.controls, GEN=GEN, DEST=DEST, V=V, TASKS=TASKS, __file__=__file__)()
    elif sys.argv[1] == "official":
        from score_verified25 import score

        i, a = sys.argv[2:]
        assert i in TASKS and a in ("gold", "empty")
        score(i, a, V, V, frozen_panel=PANEL)
