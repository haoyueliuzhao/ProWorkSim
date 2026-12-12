"""Public Verified intake for the contemporaneous three-arm effectiveness panel."""

import sys
from pathlib import Path
import sqlite3

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_adaptive_v309 as intake

old = intake.old
V = "osa-team-gain-v310-2"
DEST = intake.DEST.with_name(V)
GEN = intake.GEN.with_name(V)
PANEL = DEST / "panel.json"
PLAN = DEST / "protocol.json"
CASH = intake.CASH
ARMS = intake.ARMS
# Round-robin coverage. Public evidence only. No tests or reference fixes as selectors.
SPECS = {
    "scikit-learn__scikit-learn-14496": (
        "numeric behavior",
        "min_samples=0.1",
        "OPTICS.fit",
        ("fractional min_samples=0.1", "accept this input without a neighbor count type error"),
        ("integer min_samples", "preserve supported integer behavior"),
    ),
    "django__django-14122": (
        "cross-component",
        "wrong aggregation",
        "grouped aggregation",
        ("implicit Meta.ordering", "do not let a default ordering field split groups"),
        ("equivalent query without implicit ordering", "preserve aggregation results"),
    ),
    "astropy__astropy-8707": (
        "input compatibility",
        "accept unicode or bytes",
        "FITS Header.fromstring",
        ("Python 3 bytes representing a header", "read the header"),
        ("equivalent ASCII string", "obtain equivalent content"),
    ),
    "matplotlib__matplotlib-25332": (
        "lifecycle",
        "Pickling successful",
        "figure serialization",
        ("multi-axes figure after align_labels", "pickle the figure successfully"),
        ("same figure without alignment", "preserve serialization"),
    ),
    "pydata__xarray-6744": (
        "iteration",
        "center-justified windows",
        "DataArrayRolling iteration",
        ("manual iteration with center=True", "yield center-justified windows"),
        ("manual iteration without centering", "retain ordinary window alignment"),
    ),
    "pylint-dev__pylint-8898": (
        "configuration",
        "bad-name-rgxs =",
        "bad-name-rgxs parsing",
        (
            "a regex with a comma inside the repetition range",
            "parse the pattern intact without crashing",
        ),
        ("a list of distinct patterns", "keep separate entries distinct"),
    ),
    "sympy__sympy-21930": (
        "rendering",
        "double superscripts",
        "secondquant LaTeX",
        ("a power of a daggered operator", "render without a double superscript"),
        ("an ordinary unpowered operator", "retain its usual rendering"),
    ),
    "pytest-dev__pytest-7324": (
        "expression parsing",
        "Expression.compile",
        "Expression.compile",
        ("the expression False", "avoid the reported debug build abort"),
        ("ordinary expressions", "keep normal parsing behavior"),
    ),
    "sphinx-doc__sphinx-8551": (
        "resolution",
        "No warnings",
        "Sphinx type cross references",
        (
            "unqualified type and return type in the nested module",
            "resolve to the intended local class without ambiguity warnings",
        ),
        ("explicitly qualified class references", "preserve the intended reference"),
    ),
    "pydata__xarray-4075": (
        "numeric behavior",
        "Passing a boolean array",
        "DataArray.weighted.mean",
        ("three ones with boolean weights True, True, False", "the mean should be one"),
        ("equivalent zero-one numeric weights", "produce the same mean"),
    ),
}
TASKS = tuple(SPECS)
BALANCE = 150_000_000_000


def prepare():
    DEST.mkdir(exist_ok=True)
    GEN.mkdir(exist_ok=True)
    path = DEST / "cash.json"
    if not path.exists():
        with sqlite3.connect(CASH.as_uri() + "?mode=ro", uri=True) as db:
            used, held = db.execute(
                "select sum(case when status='settled' then amount else 0 end),sum(case when status='pending' then amount else 0 end) from calls"
            ).fetchone()
        if held:
            raise ValueError("Prior work outstanding")
        old.freeze_file(
            path,
            dict(
                ledger=str(CASH.relative_to(old.ROOT)),
                unit="nanoyuan",
                prior_paid=used,
                prior_pending=held,
                available=BALANCE,
                ceiling=used + BALANCE,
                old_ceiling=300000000000,
                authority="Reset remaining shared cash to CNY 150; previous balance included.",
            ),
        )
    old.bind(
        intake.previous.intake,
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
        intake.previous.prev.controls, GEN=GEN, DEST=DEST, V=V, TASKS=TASKS, __file__=__file__
    )()


if __name__ == "__main__":
    if sys.argv[1:] == ["prepare"]:
        prepare()
    elif sys.argv[1] == "official":
        from score_verified25 import score

        iid, arm = sys.argv[2:]
        if iid not in TASKS or arm not in ("gold", "empty"):
            raise ValueError("out of scope")
        score(iid, arm, V, V, frozen_panel=PANEL)
