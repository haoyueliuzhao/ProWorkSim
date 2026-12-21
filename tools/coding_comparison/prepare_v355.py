"""Use the existing twelve public development IDs, without touching confirmation IDs."""

import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import prepare_v347 as base  # noqa: E402

ART = base.CODE / "artifacts/local-v355"
PANEL = ART / "panel.json"
LABEL = "local-v355-controls"
DESIGN = ART.parent / "local-v355-design/panel.json"
QUOTES = {
    5940: (3, 4),
    4620: (1, 73, 89),
    36: (2, 4, 17, 23),
    3180: (2,),
    1392: (3,),
    3684: (1,),
    5136: (4, 36),
    3888: (3, 4),
    1524: (6, 14, 19),
    2532: (3, 7, 9),
    420: (4, 6, 7, 12),
    4572: (4, 5, 17),
}
base.ART, base.PANEL, base.LABEL, base.HERE = ART, PANEL, LABEL, HERE


def panel():
    design = json.loads(DESIGN.read_bytes())
    used = set(design["historical"]) | {r["instance_id"] for r in design["reserve"]}
    rows = []
    for row in design["development"]:
        n = row["index"]
        base.ANCHORS[n] = QUOTES[n]
        item = base.data_row(n, "development")
        assert item["instance_id"] == row["instance_id"] and row["instance_id"] not in used
        rows.append(item)
        used.add(item["instance_id"])
    assert len(rows) == 12
    ART.mkdir(exist_ok=True)
    with PANEL.open("x") as file:
        json.dump(
            dict(
                rows=rows,
                selection="Fixed development candidates, same public issue and quotations for all groups",
            ),
            file,
            ensure_ascii=False,
            indent=2,
        )
        file.write("\n")
    for item in rows:
        print(item["instance_id"], base.public_task(PANEL, item["instance_id"])["public_tests"])


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "panel":
        panel()
    elif op == "controls":
        try:
            base.controls(12)
        except ValueError as exc:
            # The original twelve have no in-panel reserves. Keep failures visible.
            if str(exc) != "reserve exhausted":
                raise
            rows = json.loads((ART / "controls.json").read_bytes())
            if len(rows) != 12 or not any(not r["ok"] for r in rows):
                raise
            print("Use the separate supplemental panel before freeze.")
    elif op == "grade":
        iid, k = args
        assert k in ("gold", "empty") and iid in [
            r["instance_id"] for r in json.loads(PANEL.read_bytes())["rows"]
        ]
        base.scorer().score(iid, k, LABEL, LABEL, frozen_panel=PANEL)
    else:
        raise ValueError(op)
