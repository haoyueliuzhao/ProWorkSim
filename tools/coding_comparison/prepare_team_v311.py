"""Public-only two-stage panels. Selection fixed before either stage is scored."""

from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_gain_v310_2 as prev

old = prev.old
CASH = prev.CASH
BALANCE = 200_000_000_000
# public issue excerpt, entry, behavior and compatibility comparison
PANELS = {
    "311": {
        "astropy__astropy-13033": (
            "error reporting",
            "additional required columns",
            "TimeSeries",
            ("missing required column", "identify the actual mismatch"),
            ("valid required columns", "remain accepted"),
        ),
        "django__django-13512": (
            "serialization",
            "ASCII encoding",
            "admin JSONField",
            ("Chinese text", "show readable Unicode"),
            ("ordinary JSON", "preserve JSON semantics"),
        ),
        "matplotlib__matplotlib-24026": (
            "state",
            "colors synchronized",
            "Axes.stackplot",
            ("explicit colors", "preserve the axes cycle"),
            ("ordinary plots", "preserve color sequencing"),
        ),
        "pylint-dev__pylint-6386": (
            "CLI and help",
            "help message",
            "verbose flag",
            ("short option", "accept without a value"),
            ("help and long option", "consistent flag behavior"),
        ),
        "pytest-dev__pytest-5262": (
            "stream compatibility",
            "captured output",
            "EncodedFile.mode",
            ("captured output", "report a nonbinary mode"),
            ("text writes", "still work"),
        ),
        "scikit-learn__scikit-learn-14983": (
            "two interfaces",
            "RepeatedStratifiedKFold",
            "cross validation repr",
            ("RepeatedKFold", "show constructor parameters"),
            ("RepeatedStratifiedKFold", "show constructor parameters"),
        ),
        "sphinx-doc__sphinx-8035": (
            "configuration",
            "specification of which private members",
            "autodoc",
            ("named private members", "document selected members"),
            ("unqualified private-members", "retain existing behavior"),
        ),
        "sympy__sympy-17630": (
            "chained operations",
            "block-multiplying",
            "block multiplication",
            ("repeated zero-block product", "preserve valid operations and dimensions"),
            ("single product", "preserve result"),
        ),
    },
    "312": {
        "pydata__xarray-6599": (
            "numeric regression",
            "same results",
            "polyval",
            ("timedelta64 coordinate", "match the public example"),
            ("numeric inputs", "preserve polynomial evaluation"),
        ),
        "django__django-17087": (
            "serialization and loading",
            "default=Capability.default",
            "migration",
            ("nested class method", "retain enclosing class reference"),
            ("top-level class method", "remain loadable"),
        ),
        "sympy__sympy-14248": (
            "multiple printers",
            "three printers",
            "MatrixSymbol difference",
            ("difference", "display subtraction"),
            ("other printers", "check consistent sign handling"),
        ),
        "matplotlib__matplotlib-20676": (
            "interaction",
            "axes xlimits remain",
            "SpanSelector",
            ("interactive horizontal span", "preserve plotted limits"),
            ("regular span", "preserve interaction"),
        ),
        "astropy__astropy-14369": (
            "format compatibility",
            "composite units",
            "CDS reading",
            ("composite units", "read according to documented format"),
            ("simple units", "preserve reading"),
        ),
        "pylint-dev__pylint-7080": (
            "cross-component",
            "When running recursively",
            "recursive lint",
            ("ignored paths", "exclude matching paths"),
            ("other paths", "keep linting"),
        ),
        "pytest-dev__pytest-6202": (
            "display and discovery",
            "long report output",
            "report headline",
            ("parameter id with dot and bracket", "retain exact id"),
            ("ordinary test names", "preserve names"),
        ),
        "scikit-learn__scikit-learn-10908": (
            "API state",
            "without training",
            "CountVectorizer",
            ("provided vocabulary", "allow documented vocabulary use"),
            ("untrained without vocabulary", "retain fittedness checks"),
        ),
        "sphinx-doc__sphinx-9461": (
            "introspection",
            "baseclass_class_property",
            "autodoc",
            ("classmethod and property", "document the combined pattern"),
            ("ordinary properties", "retain documentation"),
        ),
        "pydata__xarray-6721": (
            "resource use",
            "chunks attribute",
            "Dataset.chunks",
            ("local lazy dataset", "avoid data loading on metadata access"),
            ("chunked arrays", "preserve chunk information"),
        ),
        "sympy__sympy-13031": (
            "shapes",
            "hstack(M1",
            "Matrix stacking",
            ("zero-row hstack", "retain total column count"),
            ("zero-column vstack", "retain total row count"),
        ),
        "django__django-11163": (
            "bounded control",
            "no fields were requested",
            "model_to_dict",
            ("fields=[]", "return empty dict"),
            ("no explicit restriction", "retain normal field selection"),
        ),
    },
}
STAGE = next(
    (k for k, tasks in PANELS.items() if k in sys.argv or any(a in tasks for a in sys.argv)), "311"
)
SPECS = PANELS[STAGE]
TASKS = tuple(SPECS)
ARMS = ["S", "K", "I"] if STAGE == "311" else ["I", "D"]
V = "osa-team-v" + STAGE
GEN, DEST = prev.GEN.with_name(V), prev.DEST.with_name(V)
PANEL, PLAN = DEST / "panel.json", DEST / "protocol.json"
MONEY = prev.DEST.with_name("osa-team-v311") / "cash.json"


def prepare():
    MONEY.parent.mkdir(exist_ok=True)
    if not MONEY.exists():
        with sqlite3.connect(CASH.as_uri() + "?mode=ro", uri=True) as db:
            used, held = db.execute(
                "select sum(case when status='settled' then amount else 0 end),sum(case when status='pending' then amount else 0 end) from calls"
            ).fetchone()
        if held or used != 397318008800:
            raise ValueError("Unexpected prior spend or pending work")
        old.freeze_file(
            MONEY,
            dict(
                ledger=str(CASH.relative_to(old.ROOT)),
                prior_paid=used,
                available=BALANCE,
                ceiling=used + BALANCE,
                stages=["311", "312"],
                unit="nanoyuan",
            ),
        )
    DEST.mkdir(exist_ok=True)
    GEN.mkdir(exist_ok=True)
    old.bind(
        prev.intake.previous.intake,
        GEN=GEN,
        DEST=DEST,
        V=V,
        PANEL=PANEL,
        TASKS=TASKS,
        QUOTES=tuple(x[1] for x in SPECS.values()),
        STRATA=tuple(x[0] for x in SPECS.values()),
        ARMS=ARMS,
    )()
    old.bind(
        prev.intake.previous.prev.controls, GEN=GEN, DEST=DEST, V=V, TASKS=TASKS, __file__=__file__
    )()


if __name__ == "__main__":
    if sys.argv[1] == "official":
        from score_verified25 import score

        task, arm = sys.argv[2:]
        stage = next(k for k, s in PANELS.items() if task in s)
        v = "osa-team-v" + stage
        if arm not in ("gold", "empty"):
            raise ValueError(arm)
        score(task, arm, v, v, frozen_panel=prev.DEST.with_name(v) / "panel.json")
    elif sys.argv[1:] == ["prepare", STAGE]:
        prepare()
