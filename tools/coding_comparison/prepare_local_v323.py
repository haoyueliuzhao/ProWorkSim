"""Fresh local four-arm pilot. Use only public task material for intake."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v308 as base
from prepare_v317 import scopes as original

old = base.old
SPECS = {
    "django__django-16116": (
        "both --check and --dry-run",
        "makemigrations",
        "--check",
        "ordinary migration generation",
    ),
    "scikit-learn__scikit-learn-11310": (
        "how much time it takes to refit",
        "BaseSearchCV",
        "refitting",
        "search without refitting",
    ),
    "pytest-dev__pytest-8399": (
        "pytest --fixtures",
        "pytest --fixtures",
        "unittest setUpClass",
        "regular fixtures",
    ),
    "astropy__astropy-14508": (
        "force comments to be truncated",
        "io.fits.Card",
        "float with comment",
        "ordinary cards",
    ),
}
V = "osa-local-v323"
TASKS = list(SPECS)
ARMS = ["Q-S", "Q-K", "Q-I", "Q-D"]
DEST = base.DEST.with_name("local-v323")
GEN = base.GEN.with_name(V)
PANEL = DEST / "panel.json"
scope_map = old.bind(original, SPECS=SPECS)()


def prepare():
    root = Path("/data1/proworksim-zhuxinrui/local318/v323")
    for d in [GEN, GEN.parents[1] / "scores" / V]:
        target = root / d.parent.name
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not d.is_symlink():
            d.symlink_to(target, target_is_directory=True)
        if d.resolve() != target:
            raise ValueError(d)
    old.bind(
        base.intake,
        GEN=GEN,
        DEST=DEST,
        V=V,
        PANEL=PANEL,
        TASKS=TASKS,
        QUOTES=[v[0] for v in SPECS.values()],
        STRATA=[v[1] for v in SPECS.values()],
        ARMS=ARMS,
    )()
    old.bind(base.prev.controls, GEN=GEN, DEST=DEST, V=V, TASKS=TASKS, __file__=__file__)()


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare()
    elif sys.argv[1] == "official":
        from score_verified25 import score

        i, a = sys.argv[2:]
        assert i in TASKS and a in ("gold", "empty")
        score(i, a, V, V, frozen_panel=PANEL)
