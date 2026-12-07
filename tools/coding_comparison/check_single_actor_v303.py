"""Exercise the S1 identity at the actual isolated public-test transport boundary."""

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_team_value_v303 import pilot, GEN, DEST, old

iid = "pydata__xarray-6461"
managed = pilot.former.stream.managed
with TemporaryDirectory(dir=GEN / "scratch") as tmp:
    actor = managed.Actor(pilot.row_for(iid), Path(tmp) / "actor")
    actor.organization_id = "S1"
    actor.dynamic_test_pool = False
    try:
        actor.start()
        row = old.read(GEN / "S" / iid / "episode/public-test-rpc/test-0001/request.json")
        deadline = managed.runtime.first.M.DispatchDeadline(soft_seconds=300, hard_seconds=420)
        actor.bind_deadline(deadline)
        actor.world = SimpleNamespace(
            scheduled_member="member_001", live_members=lambda: ["member_001"]
        )
        q = {
            **row,
            "tree_sha256": actor.baseline["tree"]["tree_sha256"],
            "hard_deadline_monotonic": deadline.hard_at,
        }
        reply = actor.test(
            files=actor.baseline["files"],
            entry_metadata=actor.baseline["entry_metadata"],
            request=q,
        )
        assert (
            reply["execution"]["actor_id"] == "member_001"
            and reply["execution"]["command_executed"]
        )
        old.save(
            DEST / "single-public-test-control.json",
            dict(
                task=iid,
                organization=q["organization_id"],
                executed=True,
                baseline=True,
                passed=reply["passed"],
                provider_calls=0,
            ),
        )
    finally:
        actor.close()
