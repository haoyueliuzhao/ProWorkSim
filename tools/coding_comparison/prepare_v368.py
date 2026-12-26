"""Select six unseen-by-index tasks before reading any score."""

import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from prepare_v358 import base, scorer  # noqa: E402

ART = base.CODE / "artifacts/local-v368"
PANEL = ART / "panel.json"
LABEL = "local-v368-controls"
base.ART, base.PANEL, base.LABEL, base.HERE = ART, PANEL, LABEL, HERE


ANCHORS = {2004: (3,), 2244: (5,), 4452: (1,), 3996: (1,), 3600: (3, 9), 5460: (1, 10)}


def select():
    import design_v355 as design

    design.ROOT, design.RUN = base.DATA, base.DATA / "runs"
    earlier = design.read(ART.parent / "local-v355-design/panel.json")
    prior = set(earlier["historical"]) | {r["instance_id"] for r in earlier["development"]}
    for path in ART.parent.glob("local-v*/panel.json"):
        obj = design.read(path)
        if isinstance(obj, dict):
            prior.update(
                x["instance_id"]
                for x in obj.get("rows", [])
                if isinstance(x, dict) and "instance_id" in x
            )
    unused, ids = design.selection(prior, return_unused=True)
    held = {x["instance_id"] for x in earlier["reserve"]}
    ordered = [next(k for k, v in ids.items() if v == n) for n in ANCHORS]
    assert set(ordered) <= set().union(*unused.values())
    released = sorted(held.intersection(ordered))
    assert len(released) == 4
    strata = {
        repo: [k for k in ordered if k.startswith(repo + "__")]
        for repo in ("django", "sympy", "sphinx-doc")
    }
    assert all(len(v) == 2 for v in strata.values())
    rows = []
    for j, iid in enumerate(ordered):
        n = ids[iid]
        base.ANCHORS[n] = ANCHORS[n]
        rows.append(base.data_row(n, "primary" if j < 6 else "reserve"))
    assert len({x["base_tree"] for x in rows}) == len(rows) == 6
    with PANEL.open("x") as f:
        json.dump(
            dict(
                seed=design.SEED,
                primary=6,
                released_from_v355=released,
                strata=strata,
                unused={k: len(v) for k, v in unused.items()},
                rows=rows,
                selection="v355 historical and development IDs, published local panels, current generation IDs. Four unrun v355 reserves retired from confirmation. Public issue stratification. No automatic substitution.",
            ),
            f,
            indent=2,
            ensure_ascii=False,
        )
        f.write("\n")
    for row in rows:
        assert base.public_task(PANEL, row["instance_id"])["public_tests"]
        print(row["stratum"], row["instance_id"])


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "select":
        select()
    elif op == "controls":
        base.controls(6)
    elif op == "grade":
        iid, k = args
        assert k in ("gold", "empty") and iid in {
            r["instance_id"] for r in json.loads(PANEL.read_bytes())["rows"]
        }
        scorer().score(iid, k, LABEL, LABEL, frozen_panel=PANEL)
