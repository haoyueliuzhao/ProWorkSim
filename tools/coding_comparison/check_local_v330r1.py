"""Replay the interrupted fourth workers' exact public tests on saved versions."""

from concurrent.futures import ThreadPoolExecutor
import sys
from pathlib import Path
import json
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import adaptation_runtime as stream
from proworksim import software_team_v329 as team
from report_local_v318 import read

ROOT = Path(__file__).resolve().parents[2]


SOURCE = ROOT / "runs/local-v330/generation/Q-I"
DEST = ROOT / "artifacts/local-v330r1"
WORK = ROOT / "runs/local-v330r1"


def check(row):
    iid = row["instance_id"]
    ep = SOURCE / iid / "episode"
    q = read(sorted((ep / "public-test-rpc").glob("test-*/request.json"))[-1])
    before = read(ep / "actor/create-intent.json")["configuration"]
    assert q["actor_id"] == team.D and q["actor_id"] not in before["public_test_actor_pool_v247"]
    src = q["source_reference"]
    tree = read(
        ep
        / "prepared/world/control/versions"
        / src["object_id"]
        / src["version_id"]
        / (team.D + ".json")
    )
    _, compared = stream.actor_types()
    actor = stream.managed.with_test_pool(compared, SimpleNamespace(public_test_pool=team.POOL))
    with TemporaryDirectory(dir=WORK) as tmp:
        tester = actor(row, Path(tmp) / "actor", resume_test_calls=q["call_index"] - 1)
        tester.organization_id = "FREE2"
        try:
            tester.start()
            deadline = stream.managed.runtime.first.M.DispatchDeadline(
                soft_seconds=900, hard_seconds=1200
            )
            tester.bind_deadline(deadline)
            test = {**q, "hard_deadline_monotonic": deadline.hard_at}
            tester.world = SimpleNamespace(scheduled_member=team.A, live_members=lambda: team.POOL)
            args = dict(files=tree["files"], entry_metadata=tree["entry_metadata"], request=test)
            try:
                tester.test(**args)
            except ValueError as e:
                assert "scheduled live member" in str(e)
            else:
                raise AssertionError("Unscheduled tester accepted")
            tester.world.scheduled_member = team.D
            reply = tester.test(**args)
            ex = reply["execution"]
            assert ex["actor_id"] == team.D and ex["input_tree_sha256"] == q["tree_sha256"]
            assert ex.get("command_executed") and not ex.get("hidden_evaluator")
            assert ex["public_test_selection"] == q["public_test_selection"]
            result = dict(
                task=iid,
                identity=team.D,
                wrong_turn_rejected=True,
                executed=True,
                call=q["call_index"],
                source=src,
                tree=q["tree_sha256"],
                passed=reply["passed"],
                selection=q["public_test_selection"],
                model_calls=0,
            )
        finally:
            tester.close()
        result["removed"] = read(tester.folder / "cleanup.json")["owned_actor_removed"]
        (DEST / (iid + ".json")).write_text(json.dumps(result, indent=2) + "\n")
        print(result, flush=True)


if __name__ == "__main__":
    DEST.mkdir(exist_ok=True)
    WORK.mkdir(exist_ok=True, mode=0o700)
    rows = read(DEST.with_name("local-v330") / "protocol.json")["rows"]
    candidates = [
        r for r in rows if (SOURCE / r["instance_id"] / "episode/transport-fault.json").is_file()
    ]
    assert len(candidates) == 4
    with ThreadPoolExecutor(2) as pool:
        list(
            pool.map(
                check, [r for r in candidates if not (DEST / (r["instance_id"] + ".json")).exists()]
            )
        )
