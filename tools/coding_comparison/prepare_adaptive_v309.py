"""Separate intake for adaptive v309; no use of interrupted factorial slots."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v308 as previous

old, pilot = previous.old, previous.pilot
V = "osa-adaptive-v309"
DEST = previous.DEST.with_name(V)
GEN = previous.GEN.with_name(V)
PANEL = DEST / "panel.json"
PLAN = DEST / "protocol.json"
CASH = previous.CASH
ARMS = ["K", "OSA-Initial", "OSA-Dynamic"]
TASKS = (
    "sphinx-doc__sphinx-8595",
    "django__django-13417",
    "astropy__astropy-14598",
    "pydata__xarray-3095",
    "pytest-dev__pytest-7521",
    "scikit-learn__scikit-learn-15100",
)
QUOTES = (
    "No entries should be shown",
    "A property should say",
    "Should be the same",
    "IndexVariable",
    "assert out.endswith",
    "already in NFKD form",
)
STRATA = ("interpretation",) * 2 + ("cross-state",) * 2 + ("coverage",) * 2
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
