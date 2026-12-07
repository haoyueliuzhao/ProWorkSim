"""Two matched verification-duty experiments on authentic early working candidates."""

import fcntl
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_lifecycle_v301 as old
from proworksim import software_finish_v302 as finish
from proworksim.software_context_builder_v230 import identity

pilot = old.pilot
V = "osa-verification-duty-v303"
DEST = old.DEST.with_name(V)
GEN = old.GEN.with_name(V)
PLAN = DEST / "protocol.json"
ARMS = ("V-Owner", "V-Independent")
TASKS = {
    "sympy__sympy-16886": ("member_002", "morse_fix"),
    "fb-706fc4c7f1e2abf1": ("member_001", "work_root"),
}
GOAL = (
    "Start from the original public requirement and existing behavior. Form your own "
    "check target before comparing the candidate and its author's tests. Try an input "
    "that could distinguish competing interpretations. Report a reproducible finding "
    "to the implementer, or the actual scope checked. Communication remains available."
)
call = old.bind(old.call, GEN=GEN, __file__=__file__)


def prepare():
    ledger = old.read(old.PLAN)
    rows = []
    for iid, (owner, work) in TASKS.items():
        cut = pilot.GEN / "OE" / iid / "episode/first-eligible"
        b = old.read(cut / "boundary.json")
        state = old.read(cut.parent / "decisions" / f"{b['step']:04}" / "state.json")
        assert owner in state["organization_graph"]["work"][work]["authors"]
        proof = old.read(pilot.DEST / "zero-api-forks" / (iid + ".json"))
        b["manifest"] = old.read(cut / "checkpoint/manifest.json")["identity"]
        assert proof["equivalent"] and proof["manifest"] == b["manifest"]
        access = state["execution_access"][owner]
        rows.append(
            dict(
                **pilot.row_for(iid),
                owner=owner,
                package=work,
                boundary=b,
                candidate=access["workspace"],
                tree=access["workspace_tree"],
            )
        )
    p = dict(
        rows=rows,
        pilot=list(TASKS),
        arms=list(ARMS),
        goal=GOAL,
        ledger=ledger["ledger"],
        cash_ceiling=ledger["cash_ceiling"],
        primary="official code; new public evidence and adoption reported separately",
    )
    old.freeze_file(PLAN, p)
    return p


def workflow(row, arm):
    owner = row["owner"]
    verifier = (
        owner if arm == "V-Owner" else next(m for m in ("member_001", "member_002") if m != owner)
    )
    duty = (
        f"Verification assignment: {verifier} checks the candidate {row['candidate']} "
        f"of implementer {owner} for {row['package']}. {owner} handles any resulting fixes. "
        "Use ordinary publication and handoff if the checker needs this exact candidate. " + GOAL
    )

    def view(raw, actor, role, version, history, world, runtime):
        shown, meta = finish.worker_view(raw, actor, role, version, history, world, runtime)
        if role == "worker":
            shown["messages"].append(dict(role="user", content=duty))
            meta.update(shown_wire=identity(shown), verification_assignee=verifier)
        return shown, meta

    class Execution(finish.Execution):
        __init__ = old.bind(finish.Execution.__init__, worker_view=view)

    return SimpleNamespace(**{**vars(finish), "Execution": Execution, "worker_view": view})


def worker(iid, arm, p):
    row = next(r for r in p["rows"] if r["instance_id"] == iid)
    old.bind(pilot.branch, GEN=GEN, V=V, freeze=lambda: p, row_for=pilot.row_for)(
        iid,
        arm,
        workflow_module=workflow(row, arm),
        experience=False,
        pair_source="OE",
        parent_generation=pilot.GEN,
        verification_arms=ARMS,
    )


def main():
    cmd, *args = sys.argv[1:]
    if cmd == "prepare":
        prepare()
        return
    p = old.read(PLAN)
    if cmd == "go":
        GEN.mkdir(exist_ok=True, parents=True)
        with (GEN / "queue.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            results = []
            for row in p["rows"]:
                b = row["boundary"]
                result = old.bind(old.block, GEN=GEN, PLAN=PLAN, call=call)(
                    row["instance_id"],
                    ARMS,
                    "pair-blocks",
                    16000 * b["remaining_team_tokens"],
                    dict(manifest=b["manifest"]),
                )
                results.append(dict(task=row["instance_id"], **result))
                old.save(DEST / "queue.json", results)
        return
    iid, arm = args
    if iid not in TASKS or arm.removesuffix("-delivery") not in ARMS:
        raise ValueError(args)
    if cmd == "official":
        from score_verified25 import score

        if not (GEN.parents[1] / "scores" / V / arm / iid / "score.json").exists():
            score(iid, arm, V, V, frozen_panel=PLAN)
    elif cmd == "score":
        old.bind(
            pilot.score, GEN=GEN, V=V, invoke=call, fb_score=lambda i, m: pilot.fb_score(i, m, V)
        )(iid, arm)
    elif cmd == "worker" and arm in ARMS:
        worker(iid, arm, p)
    else:
        raise ValueError(args)


if __name__ == "__main__":
    main()
