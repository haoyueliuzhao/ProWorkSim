"""Focused CPU regression on epoch boundaries, dependency cancellation and exit obligations."""

from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from prepare_initial_panel_v266 import ROOT, save
from proworksim import software_work_lifecycle as life


def main():
    owner, peer = "member_001", "member_002"
    ref = dict(object_id="w", version_id="v2")
    current = dict(source_reference=ref, files_sha256="content", entry_metadata_sha256="mode")
    tasks = {
        "up": {"owner": peer, "depends_on": []},
        "down": {"owner": owner, "depends_on": ["up"]},
    }
    work = {k: dict(scope=[k]) for k in tasks}
    data = {"tests": {}, "patch_journal": {}, "products": {}}
    events = []

    def event(kind, task, actor=owner, **d):
        e = dict(kind=kind, task_id=task, actor_id=actor, sequence=len(events) + 1, **d)
        events.append(e)
        return e

    event("task_created", "up")
    event("claim", "up")
    event("test", "up")
    event("work_reopened", "up")
    event("work_reassigned", "up", previous_owner=owner)
    event("work_started", "up", peer)
    event("world:redundant_package_cancelled", "obsolete", parent="up")
    event("test", "up", peer)
    event("test", "up", peer)
    ctrl = {
        "archived_packages": {"obsolete": {"task": {"owner": peer}, "work": {"scope": ["up"]}}},
        "channel_requests": {},
    }
    open_gates = set()
    w = SimpleNamespace(
        state={"software_events": events},
        dynamic=lambda: {"work": work, "reopened_at": {"up": 4}},
        control=lambda: ctrl,
        audit_state=lambda: data,
        _task=lambda t: tasks[t],
        epoch=lambda t: int(t == "up"),
        org_current_identity=lambda a: current,
        available_workers=lambda: [owner, peer],
        _completion_current=lambda t: t in open_gates,
        protocol=lambda: {"terminal": False},
        assignment_ledger=lambda: [],
    )

    def add_test(seq, files, verified):
        data["tests"][str(seq)] = {
            **current,
            "files_sha256": files,
            "execution_status": "PASSED",
            "test_sequence": seq,
            "requirement_claims": [dict(oracle_verified=verified, requirement_id="up")],
        }

    add_test(3, "content", True)
    add_test(8, "stale", True)
    add_test(9, "content", False)
    s = life.summarize(w, history=True)
    assert s["obsolete"]["state"] == "CANCEL" and s["obsolete"]["replaced_by"] == "up"
    assert (
        s["down"]["state"] == "BLOCKED"
        and s["up"]["epoch"] == 1
        and "VERIFIED" not in s["up"]["milestones"]
    )
    assert {"REOPEN", "REASSIGN", "IN_PROGRESS"} <= s["up"]["milestones"].keys()
    open_gates.add("up")
    assert life.summarize(w)["down"]["open_blockers"] == []
    add_test(9, "content", True)
    assert life.summarize(w)["up"]["milestones"]["VERIFIED"]["event"] == 9
    data["patch_journal"]["j"] = dict(
        status="CHANGE",
        expected={"producer": peer},
        decision={"product": {"receiver": owner}},
        patch={"operations": [{"operation": "ROLE", "role": "diagnose"}]},
    )
    assert life.exit_blockers(w, peer)[0]["reason"] == "outstanding_assignment"
    data["products"]["p"] = dict(id="p", order="j", producer=peer, receiver=owner, adoptions=[])
    assert (
        life.exit_blockers(w, peer) == []
        and life.exit_blockers(w, owner)[0]["reason"] == "unhandled_addressed_product"
    )
    data["products"]["p"]["disposition"] = {"event": 10}
    assert life.exit_blockers(w, owner) == []
    save(
        ROOT / "artifacts/osa-public-verification-v273-2/lifecycle-edges.json",
        dict(
            controls="synthetic event projections; no model, Docker or new live outcomes",
            cancel_returns_scope=True,
            reopened_epoch_excludes_earlier_tests=True,
            stale_content_and_unbound_green_excluded=True,
            reassign_visible=True,
            dependency_release_visible=True,
            outstanding_sender_and_unhandled_receiver_block_exit=True,
            explicit_disposition_ends_receiver_obligation=True,
        ),
    )


if __name__ == "__main__":
    main()
