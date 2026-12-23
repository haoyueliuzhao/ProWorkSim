"""Use the four untouched environmental alternates from v357; never use its started jobs."""

# ruff: noqa:E402
import os
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import prepare_v347 as base

ART = base.CODE / "artifacts/local-v358"
PANEL = ART / "panel.json"
LABEL = "local-v358-controls"
base.ART, base.PANEL, base.HERE, base.LABEL = ART, PANEL, HERE, LABEL


def scorer():
    # These Django/SymPy/Sphinx/Matplotlib images only need the readable archive adapter.
    import score_verified25 as sc
    from score_transport_local_v318 import with_readable_inputs

    sc.ROOT, sc.RUN = base.DATA, base.RUN
    sc.run_instance = with_readable_inputs(sc.run_instance)
    return sc


def select():
    old = ART.parent / "local-v357"
    items = [
        x for x in json.loads((old / "panel.json").read_text())["rows"] if x["stratum"] == "reserve"
    ]
    assert len(items) == 4
    prior = set(json.loads((old / "protocol.json").read_text())["tasks"])
    prior.update(x.name for x in (base.DATA / "runs").glob("local-v*/generation/*/*"))
    assert not prior.intersection(x["instance_id"] for x in items)
    with PANEL.open("x") as out:
        json.dump(
            dict(
                rows=[dict(x, stratum="new") for x in items],
                selection="All four unused v357 alternates, no reuse of paused jobs or confirmation set.",
            ),
            out,
            indent=2,
            ensure_ascii=False,
        )
        out.write("\n")


if __name__ == "__main__":
    os.umask(0o077)
    op, *args = sys.argv[1:]
    if op == "select":
        select()
    elif op == "controls":
        base.controls(4)
    elif op == "grade":
        iid, key = args
        assert key in ("gold", "empty") and iid in [
            x["instance_id"] for x in json.loads(PANEL.read_text())["rows"]
        ]
        scorer().score(iid, key, LABEL, LABEL, frozen_panel=PANEL)
    else:
        raise ValueError(op)
