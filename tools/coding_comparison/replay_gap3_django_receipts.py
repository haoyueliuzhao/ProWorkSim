"""Replay only the three original public Django invocations on their recorded repository trees."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_osa_gap3_v268 import ART, GEN, ROOT, PROTOCOL, previous
from run_managed_coding import Actor, runtime
from proworksim.software_assignment_contract import World
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.storage import Store


def replay(folder):
    iid = "django__django-11138"
    spec = next(r for r in previous.read(PROTOCOL)["rows"] if r["instance_id"] == iid)
    original = next(r for r in previous.read(ART / "results.json")["rows"] if r["task"] == iid)
    episode = ROOT / original["episode"]
    world = object.__new__(World)
    world.store = Store(episode / "prepared/world")
    world.state = world.store.load()
    world.bundle_cache = BundleCache()
    frozen_observer = previous.read(episode / "actor/ready.json")["public_test_files_sha256"][
        "public_test_evidence_sha256"
    ]
    requests = sorted((episode / "public-test-rpc").glob("*/request.json"))
    if len(requests) != 3:
        raise ValueError("The three recorded invocations were not found")
    actor = Actor(spec, folder / "actor")
    rows = []
    try:
        actor.start()
        ready = previous.read(folder / "actor/ready.json")
        assert ready["public_test_files_sha256"]["public_test_evidence_sha256"] == frozen_observer
        deadline = runtime.first.M.DispatchDeadline(soft_seconds=600, hard_seconds=660)
        actor.bind_deadline(deadline)
        actor.world = SimpleNamespace(live_members=world.live_members)
        for f in requests:
            req = previous.read(f)
            historical = previous.read(f.with_name("response.json"))["execution"]
            actor.world.scheduled_member = req["actor_id"]
            _, _, bundle = world._bundle(req["actor_id"], reference=req["source_reference"])
            current = actor.test(
                files=bundle["files"],
                entry_metadata=bundle["entry_metadata"],
                request={**req, "hard_deadline_monotonic": deadline.hard_at},
            )["execution"]
            for field in (
                "source_reference",
                "input_tree_sha256",
                "public_test_selection",
                "argv",
                "counts",
                "returncode",
                "hidden_evaluator",
            ):
                if current[field] != historical[field]:
                    raise ValueError("Public replay differs from the original " + field)
            old, new = historical["test_evidence"], current["test_evidence"]
            if new["observer_sha256"] != frozen_observer or new["partial"] or new["error"]:
                raise ValueError("The current observer did not produce a complete root journal")
            (root,) = [s for s in new["sessions"] if s["root"] and not s.get("parent_run_id")]
            reports = root["test_reports"]
            counts = Counter(r["outcome"] for r in reports if r["phase"] == "call" and r["nodeid"])
            if (
                not reports
                or len(reports) != len({r["nodeid"] for r in reports})
                or sum(counts.values()) != historical["counts"]["collected"]
            ):
                raise ValueError("The root journal did not identify every executed or skipped case")
            rows.append(
                dict(
                    call=req["call_index"],
                    actor=req["actor_id"],
                    version=req["source_reference"],
                    tree=req["tree_sha256"],
                    selection=req["public_test_selection"],
                    counts=current["counts"],
                    original_request_sha256=previous.digest(f),
                    original_response_sha256=previous.digest(f.with_name("response.json")),
                    original_observer=old["observer_sha256"],
                    replay_observer=new["observer_sha256"],
                    original_named_count=sum(
                        len(s["test_reports"]) for s in old["sessions"] if s["root"]
                    ),
                    replay_named_counts=counts,
                    replay_named_cases={r["nodeid"]: r["outcome"] for r in reports},
                )
            )
    finally:
        actor.close()
    return dict(
        task=iid,
        model_calls=0,
        official_score_changes=0,
        runs=rows,
        actor_removed=previous.read(folder / "actor/cleanup.json")["owned_actor_removed"],
        frozen_results_sha256=previous.digest(ART / "results.json"),
        solver_observer_sha256=frozen_observer,
        source_sha256={
            name: sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (
                "src/proworksim/software_public_test_retention_v203_2_3_r5.py",
                "src/proworksim/software_benchmark_managed_actor_v203_2_3_r5.py",
            )
        },
    )


if __name__ == "__main__":
    with TemporaryDirectory(dir=GEN / "scratch", prefix="django-public-replay-") as tmp:
        result = replay(Path(tmp))
    previous.save(ART / "django-public-replay.json", result)
    print("Verified", [row["replay_named_counts"] for row in result["runs"]], flush=True)
