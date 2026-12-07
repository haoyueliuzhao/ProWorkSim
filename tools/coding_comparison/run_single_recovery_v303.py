"""One authorized new Xarray attempt after the shared-ledger experimental blocks."""

import fcntl
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_value_v303 as team

old, pilot = team.old, team.pilot
IID = "pydata__xarray-6461"
V = team.V + "-single-r1"
GEN = team.GEN.with_name(V)
DEST = team.DEST.with_name(V)
PLAN = DEST / "protocol.json"
call = old.bind(old.call, GEN=GEN, __file__=__file__)


def main():
    command, *args = sys.argv[1:]
    parent = old.read(team.PLAN)
    row = next(r for r in parent["rows"] if r["instance_id"] == IID)
    plan = {
        **parent,
        "pilot": [IID],
        "rows": [row],
        "arms": ["S"],
        "previous_attempt": str((team.GEN / "S" / IID).relative_to(old.ROOT)),
        "reason": "Original S1 public-test transport identity mismatch; independent new attempt",
    }
    old.freeze_file(PLAN, plan)
    if command == "prepare":
        return
    if command == "go":
        last = team.DEST.with_name("osa-verification-duty-v303-view-r1") / "queue.json"
        while not last.exists():
            time.sleep(30)
        GEN.mkdir(parents=True, exist_ok=True)
        with (GEN / "queue.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = old.bind(old.block, GEN=GEN, PLAN=PLAN, call=call)(
                IID, ["S"], "blocks", 40_000_000_000
            )
            old.save(DEST / "queue.json", [dict(task=IID, **result)])
        return
    if len(args) != 2 or args[0] != IID or args[1] not in ("S", "S-delivery"):
        raise ValueError(args)
    if command == "worker" and args[1] == "S":
        old.bind(
            pilot.branch,
            GEN=GEN,
            V=V,
            ARMS=("S",),
            freeze=lambda: plan,
            opening_seed=team.opening,
            eligible_opening=team.packet,
            make_observer=team.observer,
        )(IID, "S", workflow_module=team.single, experience=False, dynamic_override=False)
    elif command == "score":
        old.bind(pilot.score, GEN=GEN, V=V, invoke=call)(*args)
    elif command == "official":
        from score_verified25 import score

        if not (GEN.parents[1] / "scores" / V / args[1] / IID / "score.json").exists():
            score(IID, args[1], V, V, frozen_panel=PLAN)
    else:
        raise ValueError(command)


if __name__ == "__main__":
    main()
