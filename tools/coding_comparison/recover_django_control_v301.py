"""Requalify both controls before the Django block; preserve initial and revised scorer identities."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_lifecycle_v301 import ROOT, GEN, DEST, V, PLAN, read, save, freeze_file
from score_verified25 import score
from django_subtest_display_v301 import TASK

revision = V + "-subtest-display-r1"
base = GEN.parents[1] / "scores"
rows = []
for method in ("gold", "empty"):
    first = base / V / method / TASK / "score.json"
    alt = base / revision / method / TASK / "score.json"
    original = first.with_name("score-before-display-repair.json")
    if not original.exists():
        freeze_file(original, read(first))
    if not alt.exists():
        score(TASK, method, revision, V, frozen_panel=PLAN)
    rows.append(
        dict(
            task=TASK,
            method=method,
            resolved=read(alt)["resolved"],
            receipt=str(alt.relative_to(ROOT)),
            initial_receipt=str(original.relative_to(ROOT)),
        )
    )
if {r["method"]: r["resolved"] for r in rows} != {"gold": True, "empty": False}:
    raise RuntimeError(rows)
freeze_file(
    DEST / "django-control-repair.json",
    dict(method="unittest subtest label formatting only", rows=rows),
)
for r in rows:
    save(base / V / r["method"] / TASK / "score.json", r)
index = read(DEST / "environment-controls.json")
index["rows"] = [
    next(y for y in rows if y["method"] == x["method"]) if x["task"] == TASK else x
    for x in index["rows"]
]
save(DEST / "environment-controls.json", index)
