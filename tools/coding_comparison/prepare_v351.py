"""Public issue based selection, no prior scores. Reuse the existing isolation and grader."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v347 as base  # noqa: E402

ART = base.CODE / "artifacts/local-v351"
PANEL = ART / "panel.json"
LABEL = "local-v351-controls"
PRIMARY = {
    228: ("hash compatibility", 3, 9, 11),
    288: ("mocked generic classes", 2, 14, 17),
    768: ("boolean contour boundary", 5, 7, 17),
    948: ("reflected multiplication", 11, 14, 16),
    72: ("transformer output propagation", 3, 5, 9),
    108: ("quantity dtype", 1, 10, 17),
    504: ("dimension lookup collision", 7, 8, 11),
    384: ("log fixture regression", 1, 2, 12),
    60: ("docstring rendering", 3, 4, 12),
    192: ("index references", 2, 12, 26),
    2928: ("text and renderer API", 3, 7, 9),
    336: ("factorization regression", 6, 12, 14),
}
RESERVE = {
    252: ("partial views", 5, 6),
    2508: ("category regression", 3, 10),
    876: ("set conversion", 2, 6),
    84: ("splitter representation", 3, 17),
    240: ("attribute lookup", 1, 10),
    696: ("stacking dtype", 3, 7),
    588: ("capture lifetime", 3, 5),
}
base.ART, base.PANEL, base.LABEL, base.HERE = ART, PANEL, LABEL, Path(__file__).resolve()


def panel():
    prior = {p.name for p in (base.RUN / "generation").glob("*/*/*") if p.parents[1].name != LABEL}
    prior.update(p.stem for p in (base.DATA / "artifacts").glob("*/inputs/*.json"))
    local = {p.name for p in (base.DATA / "runs").glob("local-v*/generation/*/*")}
    rows = []
    for i, (kind, *anchors) in (PRIMARY | RESERVE).items():
        base.ANCHORS[i] = anchors
        row = base.data_row(i, kind)
        key = row["instance_id"]
        assert key not in local, key
        row["historical_id"] = key in prior
        rows.append(row)
    assert sum(r["historical_id"] for r in rows[:12]) == 4
    ART.mkdir(exist_ok=True)
    with PANEL.open("x") as f:
        json.dump(
            dict(
                rows=rows,
                primary=12,
                repositories=8,
                repeat_positions=[1, 2, 3, 4, 5, 6],
                seeds=[318, 319],
                selection="No local generation directory. Exclude legacy IDs in sensitivity analysis. Public references only. Same-repo reserves first. Repeats by original slot before scoring.",
            ),
            f,
            indent=2,
            ensure_ascii=False,
        )
        f.write("\n")
    for r in rows:
        assert base.public_task(PANEL, r["instance_id"])["public_tests"]
        print(r["instance_id"], r["historical_id"])


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "panel":
        panel()
    elif op == "controls":
        base.controls(12)
    elif op == "grade":
        iid, k = args
        assert k in ("gold", "empty") and iid in [
            r["instance_id"] for r in json.loads(PANEL.read_bytes())["rows"]
        ]
        base.scorer().score(iid, k, LABEL, LABEL, frozen_panel=PANEL)
