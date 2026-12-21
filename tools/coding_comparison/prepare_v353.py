"""Public issue based selection, no prior scores. Reuse the existing isolation and grader."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v347 as base  # noqa: E402

ART = base.CODE / "artifacts/local-v353"
PANEL = ART / "panel.json"
LABEL = "local-v353-controls"
PRIMARY = {
    252: ("local", 5, 6),
    1452: ("cross_module", 3, 5, 11),
    3096: ("integration", 3, 16, 21),
    2376: ("counterexample", 1, 3, 14),
    264: ("multi_file", 3),
    936: ("local", 4, 5, 6),
    2508: ("counterexample", 3, 10, 17),
    1476: ("cross_module", 8, 9, 11),
    396: ("integration", 3, 4, 6, 11),
    2580: ("multi_file", 2, 4),
    3300: ("cross_module", 3, 13, 14),
    876: ("counterexample", 2, 6, 9),
}
RESERVE = {
    672: ("local", 5, 9),
    2280: ("cross_module", 3, 11, 14, 19),
    4284: ("cross_module", 3, 10),
    2460: ("local", 1, 3),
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
        assert key not in local | prior, key
        row["historical_id"] = key in prior
        rows.append(row)
    assert sum(r["historical_id"] for r in rows[:12]) == 0
    ART.mkdir(exist_ok=True)
    with PANEL.open("x") as f:
        json.dump(
            dict(
                rows=rows,
                primary=12,
                repositories=4,
                repeat_positions=list(range(1, 13)),
                seeds=[320, 321],
                selection="12 new tasks. Both seeds paired within task. Public references only. Same-repo reserves first. Repeats by original slot before scoring.",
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
