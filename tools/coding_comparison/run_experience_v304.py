"""Whole-task matched experience comparison. Both arms use the same OSA and request builder."""

import fcntl
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_value_v303 as team
from organization_experience_v296 import cases, cards

old, pilot = team.old, team.pilot
V = "osa-matched-experience-v304"
DEST = old.DEST.with_name(V)
GEN = old.GEN.with_name(V)
PLAN = DEST / "protocol.json"
BANK = DEST / "frozen-bank.json"
ARMS = ("O0", "OE")
call = old.bind(old.call, GEN=GEN, __file__=__file__)


def retrieve(bank, stage, state, repo):
    historical = cards(bank["historical"], stage, state, repo)
    if stage == "response" and repo != "astropy/astropy":
        receipts = state["project_graph"].get("recent_public_test_receipts", [])
        matches = {}
        for r in receipts:
            if (
                r.get("execution_status") not in ("PASSED", "FAILED")
                or not r.get("tree_hash")
                or not r.get("selection")
                or not r.get("worker_id")
            ):
                continue
            key = (r["tree_hash"], old.identity(r["selection"]))
            matches.setdefault(key, set()).add(r["worker_id"])
        if any(len(m) > 1 for m in matches.values()):
            return [bank["overlap"], *historical][:2]
    return historical


def prepare():
    p = old.read(team.PLAN)
    bank = dict(
        historical=cases(),
        overlap=dict(
            id="v302-same-scope",
            stage="response",
            dimensions=["D1", "D2", "D3", "D5", "D7"],
            source="v302 Astropy matched continuation",
            observed="Both members checked the same selection; both branches retained the same incorrect candidate.",
            applicability="Check whether a distinct public behavior, counterexample or competing interpretation is still untested and feasible to investigate.",
            exception="A duplicate selection alone does not imply a missing requirement. Keep the organization if evidence suffices or no distinct check fits.",
            possible_work="Assign a distinct requirement-driven check, bind a candidate, identify who will receive and act on a finding, and leave time for a fix.",
            evidence_level="single development case, unvalidated hypothesis",
        ),
    )
    old.freeze_file(BANK, bank)
    rows = [{**r, "exposure": "one"} for r in p["rows"]]
    controls = old.read(team.DEST / "controls.json")
    assert all(controls[i] for i in team.TASKS)
    old.freeze_file(
        PLAN,
        {
            **p,
            "arms": list(ARMS),
            "rows": rows,
            "labels": {"O0": "F0", "OE": "FE"},
            "experience": "FE only; maximum one matched card per decision",
            "experience_bank_sha256": old.digest(BANK),
            "controls_source": str((team.DEST / "controls.json").relative_to(old.ROOT)),
            "pilot": list(team.TASKS),
            "reserve_per_block_nanoyuan": 80_000_000_000,
        },
    )
    # Use the same empty/populated experience field and instruction in both arms.
    for row in rows:
        pk = team.packet(row)
        choices = retrieve(bank, "opening", pk, row["repo"])
        assert all(c.get("id") for c in choices)
    return rows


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
            q = []
            for iid in p["pilot"]:
                out = old.bind(old.block, GEN=GEN, PLAN=PLAN, call=call)(
                    iid, ARMS, "blocks", 80_000_000_000
                )
                q.append(dict(task=iid, **out))
                old.save(DEST / "queue.json", q)
        return
    iid, arm = args
    if iid not in team.TASKS or arm.removesuffix("-delivery") not in ARMS:
        raise ValueError(args)
    if cmd == "worker" and arm in ARMS:
        row_for = lambda i: next(r for r in p["rows"] if r["instance_id"] == i)
        old.bind(
            pilot.branch,
            GEN=GEN,
            V=V,
            ARMS=ARMS,
            freeze=lambda: p,
            row_for=row_for,
            BANK=BANK,
            cases=lambda: old.read(BANK),
            cards=retrieve,
            opening_seed=old.bind(pilot.opening_seed, V=V, cards=retrieve),
            eligible_opening=team.packet,
            make_observer=lambda trail, pk, seed, label: pilot.make_observer(trail, pk, seed, "O0"),
        )(iid, arm, workflow_module=team.shared, experience=True, dynamic_override=True)
    elif cmd == "score":
        old.bind(
            pilot.score, GEN=GEN, V=V, invoke=call, fb_score=lambda i, m: pilot.fb_score(i, m, V)
        )(iid, arm)
    elif cmd == "official":
        from score_verified25 import score

        if not (GEN.parents[1] / "scores" / V / arm / iid / "score.json").exists():
            score(iid, arm, V, V, frozen_panel=PLAN)
    else:
        raise ValueError(args)


if __name__ == "__main__":
    main()
