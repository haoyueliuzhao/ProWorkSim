"""Public Verified panel. Run independent gold and empty controls before any team request."""
# ruff: noqa: E402 -- bootstrap the isolated project interpreter.

import sys
import os
from pathlib import Path

CODE = Path(__file__).resolve().parent
sys.path[:0] = [str(CODE), str(CODE.parent)]
import prepare_v308 as base
from prepare_v317 import scopes

old = base.old
V = "osa-local-v335"
DEST = old.ROOT / "artifacts/local-v335"
GEN = base.GEN.with_name(V)
WORK = Path("/data1/proworksim-zhuxinrui/local318/local-v335")
PANEL = DEST / "panel.json"
ARMS = ["Q-S", "Q-K", "Q-I", "Q-D"]
SPECS = {
    "django__django-11206": (
        "extremely small numbers",
        "numberformat.format",
        "small decimals",
        "ordinary decimals",
    ),
    "pytest-dev__pytest-5809": ("lexer=python3", "--pastebin", "lexer choice", "other options"),
    "pydata__xarray-4687": (
        "Using `xr.where`",
        "xr.where",
        "attribute retention",
        "default arrays",
    ),
    "scikit-learn__scikit-learn-25931": (
        "If you fit",
        "IsolationForest",
        "dataframe and contamination",
        "default contamination",
    ),
    "matplotlib__matplotlib-23314": (
        "set_visible function",
        "set_visible",
        "3D axes",
        "ordinary axes",
    ),
    "sympy__sympy-13798": (
        "pretty-printing function",
        "latex",
        "custom multiplication symbol",
        "preset choices",
    ),
    "psf__requests-1766": (
        "directive should be quoted",
        "digest auth",
        "challenge options",
        "other authentication",
    ),
    "sphinx-doc__sphinx-7462": (
        "Following notation",
        "annotation rendering",
        "empty tuple type",
        "nonempty tuple",
    ),
    "matplotlib__matplotlib-22871": (
        "January is not included",
        "ConciseDateFormatter",
        "short intervals",
        "intervals with January",
    ),
    "scikit-learn__scikit-learn-14894": (
        "When using sparse data",
        "SVM fit",
        "empty support vectors",
        "nonempty support vectors",
    ),
    "django__django-11095": (
        "Currently, We can override",
        "ModelAdmin",
        "dynamic inline selection",
        "ordinary admin",
    ),
    "matplotlib__matplotlib-23299": (
        "removes all figures",
        "get_backend",
        "inside rc_context",
        "outside rc_context",
    ),
}
TASKS = list(SPECS)
STRATA = (
    ["local"] * 2 + ["cross_module"] * 3 + ["api"] * 2 + ["regression"] * 3 + ["multi_step"] * 2
)
REPEAT = TASKS[0:1] + [TASKS[i] for i in (2, 5, 7)]
scope_map = old.bind(scopes, SPECS=SPECS)()


def install_scorer():
    import score_verified25 as sc
    from score_transport_local_v318 import with_readable_inputs

    sc.run_instance = with_readable_inputs(sc.run_instance)
    original = sc.make_test_spec

    def build(row):
        spec = original(row)
        if row["instance_id"] == "pydata__xarray-4687":
            install = "python -m pip install -e ."
            spec.eval_script_list[:] = [
                install + " --no-build-isolation --no-index || exit 1" if line == install else line
                for line in spec.eval_script_list
            ]
        return spec

    sc.make_test_spec = build
    return sc


def prepare():
    WORK.mkdir(mode=0o700, exist_ok=True)
    DEST.mkdir(exist_ok=True)
    for link in (GEN, GEN.parents[1] / "scores" / V, old.ROOT / "runs/local-v335"):
        target = WORK if link.name == "local-v335" else WORK / link.parent.name
        target.mkdir(mode=0o700, exist_ok=True)
        if not link.is_symlink():
            link.symlink_to(target, target_is_directory=True)
        assert link.resolve() == target
    used = {p.name for p in GEN.parent.glob("*/*/*") if p.parents[1] != GEN}
    used.update(p.stem for p in DEST.parent.glob("*/inputs/*.json") if p.parent.parent != DEST)
    if set(TASKS) & used:
        raise RuntimeError(set(TASKS) & used)
    old.bind(
        base.intake,
        GEN=GEN,
        DEST=DEST,
        PANEL=PANEL,
        V=V,
        TASKS=TASKS,
        STRATA=STRATA,
        QUOTES=[x[0] for x in SPECS.values()],
        ARMS=ARMS,
    )()
    old.bind(base.prev.controls, GEN=GEN, DEST=DEST, V=V, TASKS=TASKS, __file__=__file__)()


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["prepare"]:
        prepare()
    elif sys.argv[1] == "official":
        i, a = sys.argv[2:]
        assert i in TASKS and a in ("gold", "empty")
        install_scorer().score(i, a, V, V, frozen_panel=PANEL)
