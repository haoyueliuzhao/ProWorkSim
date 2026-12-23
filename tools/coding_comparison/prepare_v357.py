"""Freeze ten fresh Verified IDs outside the v355 reserve, before running controls."""

# ruff: noqa: E402
from pathlib import Path
import json
import os
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import prepare_v347 as base

ART = base.CODE / "artifacts/local-v357"
PANEL = ART / "panel.json"
LABEL = "local-v357-controls"
base.ART, base.PANEL, base.LABEL, base.HERE = ART, PANEL, LABEL, HERE
# Title plus short excerpts of the original public issue. The worker sees the full text.
QUOTES = {
    1908: (3,),
    2448: (1,),
    5400: (5,),
    5160: (2,),
    984: (5, 6, 7),
    1812: (1, 3),
    5412: (4, 7),
    3072: (3, 16),
    3672: (3, 8),
    2892: (3, 5),
    2100: (3,),
    2064: (1, 5),
    2136: (3,),
    2472: (1,),
}


def select():
    import design_v355 as design

    design.ROOT, design.RUN = base.DATA, base.DATA / "runs"
    earlier = design.read(ART.parent / "local-v355-design/panel.json")
    unused, ids = design.selection(earlier["historical"], return_unused=True)
    excluded = {r["instance_id"] for r in earlier["development"] + earlier["reserve"]}
    repos = ("django", "sympy")
    index = [[ids[i] for i in unused[repo] if i not in excluded] for repo in repos]
    order = [v for pair in zip(*index) for v in pair][:14]
    assert order == list(QUOTES), order
    base.ANCHORS.update(QUOTES)
    rows = [base.data_row(i, "primary" if j < 10 else "reserve") for j, i in enumerate(order)]
    assert len({r["base_tree"] for r in rows}) == 14
    with PANEL.open("x") as out:
        json.dump(
            dict(
                rows=rows,
                selection="v355 ID exclusions and seed, skip original development and confirmation lists, alternate five per repository; substitute control failures within repository first.",
                primary=10,
                seed=design.SEED,
            ),
            out,
            indent=2,
            ensure_ascii=False,
        )
        out.write("\n")
    for row in rows:
        assert base.public_task(PANEL, row["instance_id"])["public_tests"]
        print(row["stratum"], row["instance_id"])


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "select":
        select()
    elif op == "controls":
        base.controls(10)
    elif op == "grade":
        iid, kind = args
        assert kind in ("gold", "empty") and iid in {
            r["instance_id"] for r in json.loads(PANEL.read_bytes())["rows"]
        }
        base.scorer().score(iid, kind, LABEL, LABEL, frozen_panel=PANEL)
    else:
        raise ValueError(op)
