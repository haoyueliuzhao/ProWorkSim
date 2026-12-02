"""Check cross-checkpoint comparisons using one archived public pytest journal and scripted next results."""

from copy import deepcopy
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_react_access_v264_1 as trial
from proworksim.software_osa_events_v264 import Events
from proworksim.software_public_test_history import root_pytest_nodes


def run():
    source = trial.ROOT / "runs" / trial.SOURCES[-1][1] / "checkpoint"
    events = trial.read(source / "world/control/state.json")["software_events"]
    original = next(e for e in events if set(root_pytest_nodes(e).values()) == {"passed", "failed"})
    observed = root_pytest_nodes(original)
    passed = next(n for n, v in observed.items() if v == "passed")
    failed = next(n for n, v in observed.items() if v == "failed")
    obj = original["source_reference"]
    later = {**obj, "version_id": "scripted-next-version"}

    def compare(actor, ref, nodes):
        monitor = Events()
        monitor.restore_public_comparisons([original])
        action = dict(
            worker_id=actor,
            decision={"action": "run_tests"},
            response=dict(
                command_id="scripted-public-call",
                ok=True,
                result=dict(
                    source_reference=ref,
                    executed=True,
                    command_executed=True,
                    counts={"tests_run": len(nodes)},
                    passed=False,
                ),
            ),
        )
        return monitor.observe(1, action, {"executed_public_nodes": nodes})

    event = compare(original["actor_id"], later, {failed: "failed", passed: "failed"})
    assert event["type"] == "regression" and event["target"] == passed
    assert event["previous"]["public_test_sequence"] == original["sequence"]
    assert not compare("different-member", later, {passed: "failed"})
    assert not compare(original["actor_id"], obj, {passed: "failed"})
    assert not compare(
        original["actor_id"], {**later, "object_id": "other-tree"}, {passed: "failed"}
    )
    for flag in ("partial", "error"):
        incomplete = deepcopy(original)
        incomplete["public_execution"]["execution"]["test_evidence"][flag] = True
        assert not root_pytest_nodes(incomplete)
    incomplete = deepcopy(original)
    sessions = incomplete["public_execution"]["execution"]["test_evidence"]["sessions"]
    session = next(s for s in sessions if s.get("root"))
    session["test_reports"] = [r for r in session["test_reports"] if r["phase"] != "call"]
    assert not root_pytest_nodes(incomplete)
    trial.save(
        trial.ART / "prefix-observer-control.json",
        dict(
            original=trial.file_hash(source / "manifest.json"),
            public_test_sequence=original["sequence"],
            observed_nodes=observed,
            scripted_cross_version_event=event["type"],
            excludes_same_version_other_member_other_tree=True,
            excludes_partial_errored_or_setup_only=True,
            model_calls=0,
        ),
    )
    print("Cross-checkpoint public node control passed", flush=True)


if __name__ == "__main__":
    run()
