"""Exercise the real SDK tool and replay immutable terminal bundles without new model calls."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_adaptation_pilot_entry import fixture, pilot
from check_observer_v299 import check as observer_control
from audit_osa_closeout_v271 import frozen_world
from proworksim import software_candidate_finish as finish
from proworksim.software_benchmark_candidates_v054 import _select_last_submission_locked
from proworksim.repository_sources_v054 import RepositorySources, tree_manifest

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / "artifacts/osa-common-workflow-v300"
READ = lambda p: json.loads(p.read_bytes())


def sdk(w, rt, root):
    w.freeze_worker_graph()
    before = sorted(w.dynamic()["work"])
    for _ in range(3):
        rt.select_next()
        step = rt.step()
        if step["worker_id"] == finish.SIGNER:
            assert step["response"]["ok"], step["response"]
            break
    assert w.protocol()["terminal"] == "DELIVERED"
    value = w._tool_project_action(finish.SIGNER, finish.PROJECT, finish.TOOL, {})
    selected = _select_last_submission_locked(rt.prepared)
    assert len(w._software()["deliveries"]) == 1
    assert selected["binding"]["delivery"]["candidate_summary"]["open_packages"] == before
    assert not selected["binding"]["public_test_executed"]
    return dict(
        active_finish=value,
        open_packages=before,
        unchanged_on_repeat=True,
        exact_tree=selected["manifest"]["tree_sha256"],
        tests_executed=False,
    )


def replay():
    allrows = READ(ROOT / "artifacts/osa-original25-online-v299/historical19-audit.json")["rows"]
    specs = {
        r["instance_id"]: r
        for r in READ(ROOT / "artifacts/osa-original25-online-v299/protocol.json")["rows"]
    }
    out = []
    for r in allrows:
        task = r["task"]
        gap = r["current"] == dict(code=True, delivery=False)
        if not gap and task not in ("scikit-learn__scikit-learn-14629", "mwaskom__seaborn-3069"):
            continue
        ep = (ROOT / r["selected"]["endpoints"]).parent / "episode"
        w = frozen_world(ep, specs[task])
        w.__class__ = finish.World
        tree = tree_manifest(
            *[w._bundle(finish.SIGNER)[2][k] for k in ("files", "entry_metadata")]
        )["tree_sha256"]
        locked = READ(ROOT / r["selected"]["endpoints"])["code"]["tree"]
        assert tree == locked
        summary = w.candidate_summary(finish.SIGNER)
        entry = dict(
            task=task,
            source=summary["source_reference"],
            identical_to_scored_tree=tree,
            changed_paths=summary["changed_paths"],
            conflicts=summary["recorded_conflicts"],
            published_outside=summary["published_peer_patches_outside_tree"],
            open_packages=summary["open_packages"],
            explicit_historical_delivery=False,
        )
        verified_export = READ(ep / "closure/terminal-code/patch-receipt.json")
        assert (
            verified_export["round_trip_verified"]
            and verified_export["candidate_tree_sha256"] == tree
        )
        assert (
            sha256((ROOT / r["selected"]["patch"]).read_bytes()).hexdigest()
            == r["selected"]["sha256"]
        )
        entry["patch_round_trip_verified"] = True
        if gap:
            assert not w._software()["deliveries"]
            # Detached state only. The archived source store is read-only; this call simulates a signer choice.
            w._operation_context = {"operation_id": "offline-finish"}
            w.source_provider = RepositorySources(ep / "actor/source-manifest.json")
            assert not READ(ep / "closure/lock.json")["submitted"]
            entry["historical_automatic_save_only"] = True
            receipt = w._tool_project_action(finish.SIGNER, finish.PROJECT, finish.TOOL, {})
            assert receipt["source_reference"] == summary["source_reference"]
            entry["hypothetical_finish_accepted"] = receipt["submitted"]
        if "14629" in task:
            assert entry["conflicts"]
        if "3069" in task:
            assert all(p.startswith("tests/") for p in entry["changed_paths"])
            entry["published_implementation"] = [
                p["patch_id"]
                for p in w._software()["patches"].values()
                if p["author"] == "member_002" and "seaborn/_core/plot.py" in p["changed_paths"]
            ]
            entry["edited_in_peer_workspace"] = r["trace"]["edited_paths"].get("member_002", [])
        out.append(entry)
    assert len(out) == 7
    return out


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        result = pilot.clone_function(
            fixture.exercise, {**vars(fixture), "install": finish.install}
        )(
            Path(tmp),
            graph_control=sdk,
            execution_factory=finish.Execution,
            scripted_action=lambda member, wire: (
                (finish.TOOL, {}) if member == finish.SIGNER else ("list_files", {})
            ),
        )
    pilot.save(
        DEST / "controls.json",
        dict(sdk=result, observer=observer_control(), replays=replay(), new_api_calls=0),
    )
