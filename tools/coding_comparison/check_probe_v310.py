"""Reverted diagnostic changes must remain attributable. No provider calls."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_live_fit_v310 as pre
from proworksim.software_graph_controller_v228 import PROJECT


def probe(w, rt, team, facts):
    actor = "member_002"
    task = "public_check"
    work = w.dynamic()["work"][task]
    w._operation_context = {"operation_id": "fixture-only", "action_id": "test"}
    w.scheduled_member = actor

    def call(tool, **args):
        return w._tool_project_action(actor, PROJECT, tool, args)

    call("begin_work", task_id=task)
    call("create_file", path="probe.py", text="check = True\n")
    assert not w.restored_probe(actor, task)
    assert list(work["authors"]) == [actor]
    call("delete_file", path="probe.py")
    assert w.restored_probe(actor, task)
    result = call("run_tests")
    assert result["executed"] and result["passed"] == passing
    seq = w._latest_same_version_test(actor, w.org_current_identity(actor))["sequence"]
    if result.get("passed"):
        completion = w._action_complete_evidence(
            actor,
            PROJECT,
            task,
            work["requirement_refs"],
            seq,
            "Executed checks on restored workspace",
        )
        assert completion["new_code_patch_created"] is False
        assert list(work["authors"]) == [actor] and work["completion"]["kind"] == "evidence"

    else:
        try:
            w._action_complete_evidence(
                actor, PROJECT, task, work["requirement_refs"], seq, "Negative control"
            )
        except Exception as e:
            assert "failed" in str(e).lower() or "outstanding" in str(e).lower(), str(e)
        else:
            raise AssertionError("Failed test unexpectedly certified")
        assert work["completion"] is None and list(work["authors"]) == [actor]


if __name__ == "__main__":
    from unittest.mock import patch

    sys.path.insert(0, str(pre.old.ROOT / "tests"))
    import test_role_baseline_world_v141 as fixture

    capture = fixture.capture_repository

    def already_correct(source, *args, **kwargs):
        (source / "sample.py").write_text("value = 2\n")
        return capture(source, *args, **kwargs)

    passing = False
    pre.sdk(pre.live.DYNAMIC, "none", probe)
    print("Restored probe + failing test rejected")
    passing = True
    with patch.object(fixture, "capture_repository", already_correct):
        pre.sdk(pre.live.DYNAMIC, "none", probe)
    print("Restored probe + real passing test: evidence only, authors retained")
