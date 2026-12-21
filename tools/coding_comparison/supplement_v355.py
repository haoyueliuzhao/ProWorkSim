"""Backfill an offline control failure from the least represented available repo."""

from pathlib import Path
import sys
import os
import json

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from prepare_v355 import base, DESIGN, ART, LABEL, PANEL  # noqa: E402
from design_v355 import selection, read  # noqa: E402

S = ART / "supplement"
SRC = S / "panel.json"
SLABEL = LABEL + "-reserve"
base.ART, base.PANEL, base.LABEL, base.HERE = S, SRC, SLABEL, HERE


def freeze():
    a = read(DESIGN)
    blocked = {r["instance_id"] for r in a["development"] + a["reserve"]}
    repos, ids = selection(a["historical"], return_unused=True)
    assert not set(repos.get("sphinx-doc", [])) - blocked
    first = next(s for s in repos["sympy"] if s not in blocked)
    assert ids[first] == 2568
    base.ANCHORS[2568] = (3, 4, 6, 7)
    item = base.data_row(2568, "development replacement")
    assert item["instance_id"] == first
    S.mkdir()
    SRC.write_text(
        json.dumps(
            dict(
                rows=[item],
                selection="First remaining SymPy ID by design seed, outside both reserved lists. Sphinx has no unused eligible IDs.",
            ),
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    )
    assert base.public_task(SRC, first)["public_tests"]


def assemble():
    controls = read(ART / "controls.json")
    ids = [r["instance_id"] for r in controls if not r["ok"]]
    assert ids == ["sphinx-doc__sphinx-8269"] and len(controls) == 12
    (spare,) = read(S / "controls.json")
    assert spare["ok"]
    valid = [spare if not v["ok"] else v for v in controls]
    table = {r["instance_id"]: r for r in read(PANEL)["rows"] + read(SRC)["rows"]}
    with (ART / "qualified.json").open("x") as f:
        json.dump(
            dict(rows=[table[v["instance_id"]] for v in valid], controls=valid, excluded=ids),
            f,
            indent=2,
            ensure_ascii=False,
        )
        f.write("\n")


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "panel":
        freeze()
    elif op == "controls":
        base.controls(1)
    elif op == "grade":
        iid, k = args
        assert k in ("gold", "empty") and iid == read(SRC)["rows"][0]["instance_id"]
        base.scorer().score(iid, k, SLABEL, SLABEL, frozen_panel=SRC)
    elif op == "assemble":
        assemble()
    else:
        raise ValueError(op)
