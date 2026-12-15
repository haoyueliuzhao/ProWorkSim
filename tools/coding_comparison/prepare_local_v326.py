"""New fixed pairs. Choose by published dataset order within repository before scoring."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v308 as base
from prepare_v317 import scopes

old = base.old
V = "osa-local-v326"
GEN = base.GEN.with_name(V)
DEST = base.DEST.with_name("local-v326")
PANEL = DEST / "panel.json"
ARMS = ["Q-" + x for x in "ABCD"]
SPECS = {
    "scikit-learn__scikit-learn-11578": (
        "neg_log_loss",
        "LogisticRegressionCV",
        "multinomial probabilities",
        "other scoring modes",
    ),
    "django__django-10914": (
        "FILE_UPLOAD_PERMISSIONS",
        "file uploads",
        "default permissions",
        "explicit permissions",
    ),
    "matplotlib__matplotlib-20488": (
        "test_huge_range_log",
        "image display",
        "large logarithmic range",
        "ordinary images",
    ),
    "pydata__xarray-2905": (
        "class HasValues",
        "Variable.__setitem__",
        "object with values",
        "ordinary object assignment",
    ),
    "sympy__sympy-13480": ("e.subs(x, 2)", "subs", "integer substitution", "other substitutions"),
    "pytest-dev__pytest-5631": (
        "new=np.array",
        "collection",
        "patched array",
        "ordinary mock patch",
    ),
    "sphinx-doc__sphinx-10466": (
        "locations is duplicated",
        "gettext",
        "repeated locations",
        "distinct source locations",
    ),
    "astropy__astropy-7671": (
        "minversion('numpy'",
        "minversion",
        "development versions",
        "release versions",
    ),
}
TASKS = list(SPECS)
scope_map = old.bind(scopes, SPECS=SPECS)()


def prepare():
    if not PANEL.exists():
        used = {p.name for p in GEN.parent.glob("*/*/*") if p.parents[1] != GEN}
        used.update(p.stem for p in DEST.parent.glob("*/inputs/*.json") if p.parent.parent != DEST)
        if set(TASKS) & used:
            raise ValueError("Previously used panel")
    root = Path("/data1/proworksim-zhuxinrui/local318/v326")
    for d in [GEN, GEN.parents[1] / "scores" / V]:
        target = root / d.parent.name
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not d.is_symlink():
            d.symlink_to(target, target_is_directory=True)
        assert d.resolve() == target
    old.bind(
        base.intake,
        GEN=GEN,
        DEST=DEST,
        V=V,
        PANEL=PANEL,
        TASKS=TASKS,
        QUOTES=[x[0] for x in SPECS.values()],
        STRATA=[x[1] for x in SPECS.values()],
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
