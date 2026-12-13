"""D-only independent retest of v315 failures plus a separate interrupted-case recovery."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_v315_2 as revision
from run_team_v315_2 import base, old

V = "osa-team-v315-2-retest"
GEN = base.GEN.with_name(V)
DEST = base.DEST.with_name(V)
PLAN = DEST / "protocol.json"
PAUSE = GEN / "PAUSE"
ORIGINAL = base.DEST / "full-outcomes.json"
PARENT = old.read(base.PLAN)
ROWS = [r for r in old.read(ORIGINAL)["rows"] if r["arm"] == "D"]
PRIMARY = [r["task"] for r in ROWS if r["status"] == "closed" and r["code"] is False]
RECOVERY = [r["task"] for r in ROWS if r["status"] == "technical_unknown"]
TASKS = PRIMARY + RECOVERY
CAP = PARENT["cash_ceiling"]
START = 726_961_166_320


class Meter(base.r.Meter):
    def reserve(self, slot, rid, upper):
        if PAUSE.exists():
            raise RuntimeError("Paused before request")
        return super().reserve(slot, rid, upper)


def protocol():
    if len(PRIMARY) != 5 or RECOVERY != ["sphinx-doc__sphinx-9461"]:
        raise RuntimeError("Parent endpoint population changed")
    p = revision.protocol(
        dict(opening_nanoyuan=START, available_nanoyuan=CAP - START, cash_ceiling=CAP)
    )
    p["sources"][Path(__file__).name] = old.digest(Path(__file__))
    p.update(
        version=V,
        arms=["D"],
        pilot=TASKS,
        workers=len(TASKS),
        graders=4,
        rows=[r for r in p["rows"] if r["instance_id"] in TASKS],
        behavior_scope={i: p["behavior_scope"][i] for i in TASKS},
        primary="Original D official failures only. Compare format failures per model opportunity, official code and correct delivery.",
        design=dict(D="v315.2 dynamic from clean baseline and original pre-worker OSA opening"),
        paired=PRIMARY,
        separate_recovery=RECOVERY,
        limits="One fresh attempt per task. Outcome-selected development subset. No new opening, prior worker or grading feedback, experience or C/N. Not an estimate for the full panel.",
        costs="Same cumulative ledger ceiling. Opening tokens debited from 5M per team, already paid. Only new requests billed.",
        parent_outcomes=old.digest(ORIGINAL),
        parent_protocol=old.digest(base.PLAN),
        opening_hashes={i: old.digest(base.DEST / "openings" / (i + ".json")) for i in TASKS},
    )
    for row in p["rows"]:
        task = row["instance_id"]
        seed = base.opening(None, row, "D", base.packet(row), p, [])
        if seed != old.read(base.GEN / "D" / task / "opening.json"):
            raise ValueError("Opening identity mismatch")
    return p


def run():
    p = protocol()
    if sys.argv[1:] == ["freeze"]:
        if base.windows.ledger() != (START, 0):
            raise RuntimeError("Prior ledger not settled or changed")
        DEST.mkdir(exist_ok=True)
        old.freeze_file(PLAN, p)
        return
    if old.read(PLAN) != p:
        raise RuntimeError("Drift since registration")
    if sys.argv[1:] == ["go"]:
        (GEN / "logs").mkdir(exist_ok=True, parents=True)
    invoke = old.bind(base.invoke, __file__=__file__, GEN=GEN)
    admit = old.bind(
        base.prev.batch.admit,
        GEN=GEN,
        CASH=base.CASH,
        TASKS=TASKS,
        ARMS=["D"],
        RESERVE=p["reserve"],
        CAP=CAP,
    )
    observer = old.bind(
        base.observer, GEN=GEN, multi_observer=old.bind(base.multi_observer, GEN=GEN)
    )
    main = old.bind(
        revision.runner(p),
        __file__=__file__,
        V=V,
        PLAN=PLAN,
        GEN=GEN,
        DEST=DEST,
        ARMS=["D"],
        TASKS=TASKS,
        admitted=admit,
        PAUSED=PAUSE,
        Account=Meter,
        observer=observer,
        opening=base.opening,
        invoke=invoke,
        execute=old.bind(base.execute, GEN=GEN, invoke=invoke),
        grade=old.bind(base.grade, GEN=GEN, invoke=invoke),
    )
    main()


if __name__ == "__main__":
    run()
