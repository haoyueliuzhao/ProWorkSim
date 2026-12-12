"""Only public task material is carried into the v308 planning and execution folders."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_v307 as prev

old, pilot, prior = prev.old, prev.pilot, prev.prior
V = "osa-coordination-v308"
DEST = prev.DEST.with_name(V)
GEN = prev.GEN.with_name(V)
PANEL = DEST / "panel.json"
PLAN = DEST / "protocol.json"
CASH = prev.CASH
TASKS = ("scikit-learn__scikit-learn-13124", "pytest-dev__pytest-7490", "django__django-15252")
QUOTES = ("Regarding the shuffle parameter", "request.node.add_marker", "We have a multi-db setup")
STRATA = ("competing interpretations", "independent test design", "cross-database routing")
ARMS = ["A", "B", "C"]


def intake():
    if PANEL.exists():
        return

    def source(row, **kw):
        prior.source_packet(
            row, generation=GEN, artifacts=GEN, container_label="proworksim.v308.intake"
        )

    used = {p.parent.name for p in GEN.parent.glob("*/*/*/started.json")}
    used.update(p.stem for p in DEST.parent.glob("osa-*/inputs/*.json") if p.parent.parent != DEST)
    if set(TASKS) & used:
        raise ValueError("Prior exposure in recorded panel")
    GEN.mkdir(parents=True, exist_ok=True)
    stage = GEN / "intake.json"
    old.bind(
        prior.prepare,
        V=V,
        DEST=DEST,
        GEN=GEN,
        PLAN=stage,
        TASKS=TASKS,
        QUOTES=QUOTES,
        STRATA=STRATA,
        source_packet=source,
        create=lambda path: None,
    )()
    rows = old.read(stage)["rows"]
    for row in rows:
        iid = row["instance_id"]
        pk = old.read(DEST / "inputs" / (iid + ".json"))
        assert old.identity(pk) == row["input_sha256"]
        prev.graph(pk)
    old.freeze_file(
        PANEL,
        dict(
            rows=rows,
            pilot=list(TASKS),
            arms=ARMS,
            benchmark="Verified",
            experience=False,
            training=False,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        intake()
        old.bind(prev.controls, GEN=GEN, DEST=DEST, V=V, TASKS=TASKS, __file__=__file__)()
    elif sys.argv[1] == "official":
        from score_verified25 import score

        i, a = sys.argv[2:]
        assert i in TASKS and a in ("gold", "empty")
        score(i, a, V, V, frozen_panel=PANEL)
