"""Exercise native Worker actions and replay the six previously missed finishes."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_lifecycle_v301 import fixture, pilot, sdk
from prepare_lifecycle_v301 import ROOT, read, save
from proworksim import software_finish_v302 as workflow


def run():
    historical = ROOT / "artifacts/osa-lifecycle-v301/main-finish-gap-audit.json"
    cases = []
    for row in read(historical):
        original = row["last_three"][-1]["request"]
        packet = read(ROOT / original)["payload"]
        wire = deepcopy(packet["wire"])
        assert packet["member_id"] == workflow.SIGNER
        message = wire["messages"][-1]["content"]
        assert message.startswith(workflow.PREFIX)
        summary = json.loads(message[len(workflow.PREFIX) :])
        # A view replay, independent of a historical scheduler. Final settled
        # usage cannot supply the pre-call balance at this request.
        workflow.present(wire, summary, None)
        names = [t["function"]["name"] for t in wire["tools"]]
        card = json.loads(wire["messages"][-1]["content"])
        assert workflow.TOOL in names and "record_public_check" not in names
        assert card["current_version"] == summary["source_reference"]
        assert card["conflicts"] == summary["recorded_conflicts"]
        assert (
            card["published_peer_patches_outside_tree"]
            == summary["published_peer_patches_outside_tree"]
        )
        assert all(
            r["source_reference"] == card["current_version"]
            for r in summary["public_checks_on_current_version"]
        )
        cases.append(
            dict(
                task=row["task"],
                arm=row["arm"],
                request=original,
                version=card["current_version"],
                receipts=card["recent_checks_on_this_version"],
            )
        )
    seq = iter(
        [
            (
                "send_message",
                dict(recipient="member_002", task_id="work_root", body="Checking public behavior."),
            ),
            ("run_tests", {}),
            ("begin_work", {"task_id": "work_root"}),
            ("write_file", {"path": "sample.py", "text": "value = 2\n"}),
            ("run_tests", {}),
            (workflow.TOOL, {}),
        ]
    )

    def choice(member, wire):
        return next(seq) if member == workflow.SIGNER else ("list_files", {})

    def check(w, rt, root):
        assert w._message_link("work_root", "member_002", "member_001")
        assert not w._message_link("work_root", "member_003", "member_001")
        assert not w._message_link("work_root", "member_001", "member_001")
        assert not w._message_link("unregistered", "member_002", "member_001")
        budget = dict(
            available_tokens=1500,
            records={
                "r": dict(
                    member=workflow.SIGNER,
                    status="settled",
                    reservation={"input_token_reservation": 1000, "output_token_reservation": 500},
                )
            },
        )
        assert rt.delivery_window(budget) == (workflow.SIGNER, 1500)
        result = sdk(w, rt, root)
        assert any(
            e.get("body") == "Checking public behavior." and e.get("task_id") == "work_root"
            for e in w.state["software_events"]
        )
        return result

    with TemporaryDirectory() as work:
        result = pilot.clone_function(
            fixture.exercise, {**vars(fixture), "install": workflow.install}
        )(
            Path(work),
            graph_control=check,
            execution_factory=workflow.Execution,
            scripted_action=choice,
        )
    assert len(cases) == 6
    save(
        ROOT / "artifacts/osa-restored-pair-v302/common-workflow-control.json",
        dict(
            provider_calls=0,
            replay_scope="final signer views; no counterfactual outcome",
            cases=cases,
            sdk=result,
        ),
    )


if __name__ == "__main__":
    run()
