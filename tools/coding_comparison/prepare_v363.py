"""Select eight unseen-by-index tasks before reading any score."""

import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from prepare_v358 import base, scorer  # noqa: E402

ART = base.CODE / "artifacts/local-v363"
PANEL = ART / "panel.json"
LABEL = "local-v363-controls"
base.ART, base.PANEL, base.LABEL, base.HERE = ART, PANEL, LABEL, HERE


def select():
    import design_v355 as design

    design.ROOT, design.RUN = base.DATA, base.DATA / "runs"
    earlier = design.read(ART.parent / "local-v355-design/panel.json")
    prior = set(earlier["historical"]) | {
        r["instance_id"] for r in earlier["development"] + earlier["reserve"]
    }
    for path in ART.parent.glob("local-v*/panel.json"):
        obj = design.read(path)
        if isinstance(obj, dict):
            prior.update(
                x["instance_id"]
                for x in obj.get("rows", [])
                if isinstance(x, dict) and "instance_id" in x
            )
    unused, ids = design.selection(prior, return_unused=True)
    # Round robin from the two remaining repositories, preserving v355 hash order.
    ordered = [v for i in range(10) for repo in sorted(unused) for v in unused[repo][i : i + 1]][
        :11
    ]
    rows = []
    for j, iid in enumerate(ordered):
        n = ids[iid]
        lines = design.read(
            design.RUN / f"software-benchmark-v064/full-verified-r1/configs/{n}.json"
        )["public_task"]["problem_statement"].splitlines()
        base.ANCHORS[n] = [
            i
            for i, line in enumerate(lines)
            if i and len(line.strip()) >= 35 and "last modified" not in line and len(line) < 350
        ][:2]
        rows.append(base.data_row(n, "primary" if j < 8 else "reserve"))
    assert len({x["base_tree"] for x in rows}) == len(rows) >= 8
    with PANEL.open("x") as f:
        json.dump(
            dict(
                seed=design.SEED,
                primary=8,
                unused={k: len(v) for k, v in unused.items()},
                rows=rows,
                selection="v355 historical IDs + all published local panels + reserve + current generation IDs. Round robin. Same repository substitution first, controls only.",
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
        base.controls(8)
    elif op == "grade":
        iid, k = args
        assert k in ("gold", "empty") and iid in {
            r["instance_id"] for r in json.loads(PANEL.read_bytes())["rows"]
        }
        scorer().score(iid, k, LABEL, LABEL, frozen_panel=PANEL)
