"""Separate identities for the lossless first-draft comparison. Never redraw the opening."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_v308 as base
import replay_opening_v308_1 as fixed
from prepare_v308 import old, ARMS, TASKS, CASH, PLAN as PREVIOUS, DEST as ORIGINAL, pilot

GEN, DEST, V = fixed.GEN, fixed.DEST, fixed.V
PLAN = DEST / "protocol.json"
invoke = old.bind(base.batch.invoke, __file__=__file__, GEN=GEN)
execute = old.bind(base.batch.execute, GEN=GEN, invoke=invoke)
grade = old.bind(base.batch.grade, GEN=GEN, invoke=invoke)


def protocol():
    previous = base.protocol()
    if previous != old.read(PREVIOUS):
        raise ValueError("Parent source changed")
    graph_ids = {}
    for row in previous["rows"]:
        iid = row["instance_id"]
        p = old.read(DEST / "openings" / (iid + ".json"))
        packet = old.bind(old.packet, DEST=ORIGINAL)(row)
        if (
            fixed.compile_graph(packet, p["fields"]) != p["graph"]
            or old.identity(p["graph"]) != p["graph_hash"]
        ):
            raise ValueError("Unbound role assignment")
        graph_ids[iid] = p["graph_hash"]
    if graph_ids != {v["task"]: v["graph"] for v in old.read(DEST / "projection.json")["checks"]}:
        raise ValueError("Unverified views")
    return {
        **previous,
        "revision": V,
        "parent": old.digest(PREVIOUS),
        "graphs": graph_ids,
        "runner_revision": old.digest(Path(__file__)),
        "compiler_revision": old.digest(Path(fixed.__file__)),
        "replay": old.digest(DEST / "replay.json"),
        "opening_spec": fixed.SPEC,
        "shared_planners": 0,
        "accounting": "Reuse first draft without any new planning calls. Subtract its measured tokens from every arm. Charge planning only in v308. Separate comparison, never pool with fallback arms.",
    }


def opening(root, row, arm, pk, account, bank):
    r = old.read(DEST / "openings" / (row["instance_id"] + ".json"))
    if bank or r["graph_hash"] != account["graphs"][row["instance_id"]]:
        raise ValueError("Not a frozen first draft")
    return dict(tokens=r["tokens"], graph=r["graph"], status=r["status"])


def main():
    cmd, *args = sys.argv[1:]
    p = protocol()
    if cmd == "freeze":
        return old.freeze_file(PLAN, p)
    if old.read(PLAN) != p:
        raise ValueError("Protocol changed")
    if cmd == "go":
        GEN.mkdir(exist_ok=True, parents=True)
        (GEN / "logs").mkdir(exist_ok=True)
        admit = old.bind(
            base.batch.admit,
            GEN=GEN,
            CASH=CASH,
            TASKS=TASKS,
            ARMS=ARMS,
            RESERVE=base.RESERVE,
            CAP=base.CAP,
        )
        # The queue lock is batch-local. Admission and every request use the original shared SQLite ledger.
        return old.bind(
            base.batch.go,
            GEN=GEN,
            DEST=DEST,
            CASH=GEN / "queue.lock",
            TASKS=TASKS,
            ARMS=ARMS,
            admit=admit,
            execute=execute,
            grade=grade,
        )(p)
    iid, arm = args
    if iid not in TASKS or arm.removesuffix("-delivery") not in ARMS:
        raise ValueError("Outside panel")

    def row_for(t):
        return next(row for row in p["rows"] if row["instance_id"] == t)

    if cmd == "worker" and arm in ARMS:
        return old.bind(
            pilot.branch,
            GEN=GEN,
            V=V,
            TEAM=p["team_tokens"],
            ARMS=ARMS,
            freeze=lambda: p,
            row_for=row_for,
            eligible_opening=old.bind(old.packet, DEST=ORIGINAL),
            opening_seed=opening,
            make_observer=base.observe,
            disposition_wire=base.mid,
        )(
            iid,
            arm,
            workflow_module=base.mod.workflow(arm),
            experience=False,
            dynamic_override=arm == "C",
        )
    if cmd == "score":
        return old.bind(pilot.score, GEN=GEN, V=V, row_for=row_for, invoke=invoke)(iid, arm)
    if cmd == "official":
        from score_verified25 import score

        if not (GEN.parents[1] / "scores" / V / arm / iid / "score.json").exists():
            score(iid, arm, V, V, frozen_panel=PLAN)
    else:
        raise ValueError(cmd)


if __name__ == "__main__":
    main()
