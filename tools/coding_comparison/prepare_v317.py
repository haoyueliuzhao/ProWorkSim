"""Public-only fixed panel for the v317 paired pilot."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v308 as base

old = base.old
V = "osa-complement-v317"
GEN = base.GEN.with_name(V)
DEST = base.DEST.with_name(V)
PANEL = DEST / "panel.json"
SPECS = {
    "pydata__xarray-3305": (
        "keep_attrs=True",
        "DataArray.quantile",
        "attribute retention",
        "default behavior",
    ),
    "sympy__sympy-12489": ("subclassing issue", "Permutation", "subclasses", "normal construction"),
    "django__django-10097": ("RFC 1738", "URLValidator", "invalid user information", "valid URL"),
    "pytest-dev__pytest-7982": (
        "should be followed",
        "collection",
        "directory symlink",
        "regular directory",
    ),
    "matplotlib__matplotlib-20826": (
        "When using shared axes",
        "ax.clear",
        "shared axis ticks",
        "unshared axes",
    ),
    "scikit-learn__scikit-learn-12585": (
        "estimator types",
        "clone",
        "class as parameter",
        "estimator instance",
    ),
    "sphinx-doc__sphinx-11445": (
        "do not render",
        "rst_prolog",
        "domain directive title",
        "ordinary title",
    ),
    "astropy__astropy-8872": (
        "np.float16",
        "Quantity",
        "float16 preservation",
        "other floating point types",
    ),
    "pylint-dev__pylint-6903": (
        "parallel stages",
        "pylint --jobs",
        "parallelism in containers",
        "explicit job count",
    ),
    "psf__requests-2931": ("requests.put", "request body", "binary payload", "ordinary text body"),
    "django__django-10999": (
        "negative durations",
        "parse_duration",
        "signed components",
        "ordinary duration",
    ),
    "sympy__sympy-13372": ("Mul(Max", "evalf", "unevaluated product", "permuted arguments"),
    "matplotlib__matplotlib-20859": ("Adding a legend", "legend", "SubFigure", "Figure"),
    "scikit-learn__scikit-learn-10297": (
        "Parameter store_cv_values",
        "RidgeClassifierCV",
        "store_cv_values",
        "default constructor",
    ),
    "astropy__astropy-7336": (
        "return value",
        "quantity_input",
        "annotated constructor",
        "ordinary function",
    ),
    "sphinx-doc__sphinx-10435": (
        "space character",
        "LaTeX",
        "inline code whitespace",
        "ordinary text",
    ),
    "pytest-dev__pytest-5787": (
        "test_chained_exception",
        "exception serialization",
        "chained exception",
        "single exception",
    ),
    "pydata__xarray-4695": (
        "method",
        "DataArray.loc",
        "dimension named method",
        "ordinary dimension",
    ),
    "django__django-11066": (
        "dynamic database router",
        "RenameContentType",
        "non-default database",
        "default database",
    ),
    "sympy__sympy-13091": ("reflected method", "comparison", "unknown type", "known type"),
}
TASKS = list(SPECS)
ARMS = "ABCD"


def scopes():
    return {
        i: dict(
            P1=dict(
                entry=e,
                input=u,
                expected="Match the public issue's expected behavior",
                requirements=["R1", "R2"],
                basis="public issue, check applicability",
            ),
            P2=dict(
                entry=e,
                input=v,
                expected="Preserve compatible behavior",
                requirements=["R1"],
                basis="possible compatibility check, not an extra requirement",
            ),
        )
        for i, (_, e, u, v) in SPECS.items()
    }


def prepare():
    if not PANEL.exists():
        seen = {p.name for p in GEN.parent.glob("*/*/*") if p.name in TASKS and p.parents[1] != GEN}
        if seen:
            raise ValueError(seen)
        if not GEN.is_symlink():
            storage = Path("/data1/proworksim-zhuxinrui") / V
            storage.mkdir(mode=0o700, exist_ok=True)
            GEN.symlink_to(storage, target_is_directory=True)
        old.bind(
            base.intake,
            GEN=GEN,
            DEST=DEST,
            V=V,
            PANEL=PANEL,
            TASKS=TASKS,
            QUOTES=[v[0] for v in SPECS.values()],
            STRATA=[v[1] for v in SPECS.values()],
            ARMS=list(ARMS),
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
