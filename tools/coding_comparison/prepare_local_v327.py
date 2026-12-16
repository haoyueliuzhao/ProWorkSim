"""Stratified public-only selection for the no-experience organization pilot."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v308 as base
from prepare_v317 import scopes

old = base.old
V = "osa-local-v327"
DEST = base.DEST.with_name("local-v327")
GEN = base.GEN.with_name(V)
PANEL = DEST / "panel.json"
ARMS = ["Q-S", "Q-K", "Q-I", "Q-D"]
SPECS = {
    "scikit-learn__scikit-learn-13439": (
        "pipe[:len(pipe)]",
        "Pipeline",
        "pipeline length",
        "existing indexing",
    ),
    "django__django-11119": (
        "autoescape=False",
        "Engine.render_to_string",
        "disabled autoescape",
        "default behavior",
    ),
    "sympy__sympy-13647": (
        "sm.eye(6)",
        "Matrix.col_insert",
        "matrix insertion",
        "unchanged columns",
    ),
    "pydata__xarray-6992": (
        "reset_index",
        "Dataset",
        "index operations and representation",
        "ordinary dataset",
    ),
    "django__django-11099": (
        "ASCIIUsernameValidator",
        "username validators",
        "trailing newline",
        "valid username",
    ),
    "sphinx-doc__sphinx-10614": (
        "404 page",
        "inheritance diagram",
        "nested SVG links",
        "default output",
    ),
    "scikit-learn__scikit-learn-13328": (
        "boolean predictors",
        "HuberRegressor.fit",
        "boolean input",
        "numeric predictors",
    ),
    "django__django-13786": (
        "options={}",
        "squashmigrations",
        "combining model operations",
        "other model options",
    ),
}
TASKS = list(SPECS)
STRATA = ["local", "call_chain", "compatibility", "dependency"] * 2
scope_map = old.bind(scopes, SPECS=SPECS)()


def prepare():
    if not PANEL.exists():
        used = {p.name for p in GEN.parent.glob("*/*/*") if p.parents[1] != GEN}
        used.update(p.stem for p in DEST.parent.glob("*/inputs/*.json") if p.parent.parent != DEST)
        if set(TASKS) & used:
            raise ValueError("Prior exposure in recorded development panel")
    root = old.ROOT / "runs/local-v327"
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
