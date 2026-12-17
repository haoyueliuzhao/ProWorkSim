"""Stratified public-only selection for the no-experience organization pilot."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v308 as base
from prepare_v317 import scopes

old = base.old
V = "osa-local-v330"
DEST = base.DEST.with_name("local-v330")
GEN = base.GEN.with_name(V)
PANEL = DEST / "panel.json"
ARMS = ["Q-S", "Q-K", "Q-I", "Q-D"]
SPECS = {
    "django__django-11179": (
        "should be set to None",
        "Model.delete",
        "instance without dependencies",
        "normal deletion",
    ),
    "sympy__sympy-14531": (
        "the setting was ignored",
        "sstr",
        "nested expressions",
        "standalone expressions",
    ),
    "scikit-learn__scikit-learn-14087": (
        "without* refitting",
        "LogisticRegressionCV",
        "refit=False",
        "default refit",
    ),
    "sphinx-doc__sphinx-7454": (
        "is not clickable",
        "autodoc_typehints",
        "return annotation None",
        "other type hints",
    ),
    "django__django-11141": (
        "implicitly a namespace package",
        "migrate",
        "namespace migrations",
        "regular package",
    ),
    "pydata__xarray-7233": (
        "stay as coordinates",
        "Coarsen.construct",
        "auxiliary coordinates",
        "dimension coordinates",
    ),
    "scikit-learn__scikit-learn-25232": (
        "first imputation round",
        "IterativeImputer",
        "constant strategy",
        "existing strategies",
    ),
    "django__django-11211": (
        "create model with UUID",
        "prefetch_related",
        "GenericForeignKey to UUID",
        "ordinary keys",
    ),
}
TASKS = list(SPECS)
STRATA = [
    "local",
    "propagation",
    "compatibility",
    "rendering",
    "discovery",
    "metadata",
    "configuration",
    "cross_model",
]
scope_map = old.bind(scopes, SPECS=SPECS)()


def prepare():
    if not PANEL.exists():
        used = {p.name for p in GEN.parent.glob("*/*/*") if p.parents[1] != GEN}
        used.update(p.stem for p in DEST.parent.glob("*/inputs/*.json") if p.parent.parent != DEST)
        if set(TASKS) & used:
            raise ValueError("Prior exposure in recorded development panel")
    root = old.ROOT / "runs/local-v330"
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
        QUOTES=[v[0] for v in SPECS.values()],
        STRATA=STRATA,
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
