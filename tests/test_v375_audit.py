"""Local fixtures. No model, container or remote service."""

from copy import deepcopy
from unittest.mock import patch
from proworksim_coding import actor, evidence, managed


def test_actor_and_host_bind_same_test_environment(tmp_path):
    entry = dict(
        command="cd /testbed && " + evidence.PYTHON + " tests/runtests.py --noinput --parallel 1",
        runner="django",
    )
    task = dict(
        actor_image="sha256:" + "a" * 64,
        public_tests=entry,
        verification=True,
        base_tree="candidate",
        actor_head="commit",
        issue="fixture",
        instance_id="fixture",
    )
    with (
        patch.object(actor.subprocess, "Popen"),
        patch.object(actor.Actor, "send") as send,
        patch.object(actor.Actor, "read", return_value={"ready": "candidate"}),
    ):
        a = actor.Actor(task, "A", True, tmp_path, "fixture")
    cfg = send.call_args.args[0]["public_tests"]
    assert (
        cfg == a.public_tests == dict(entry, image=task["actor_image"], base_tree=task["base_tree"])
    )
    assert "image" not in entry
    runs = [
        dict(tree=tree, exit_code=code, output=output, duration=1, test_hash="same")
        for tree, code, output in [
            ("old", 1, "Ran 1 test in 1s\n\nFAILED (failures=1)"),
            ("candidate", 0, "Ran 1 test in 1s\n\nOK"),
        ]
    ]
    raw = dict(target="fixtures", mode="compare", runs=runs)
    sdk = evidence.structured_check(raw, cfg, "candidate", "candidate")
    assert sdk["test_run"]["environment_hash"]
    assert evidence.check_feedback(sdk)["comparison"] == "failed_to_passed"
    records = [raw, dict(raw, tree="candidate", finding="F1")]
    with patch.object(
        a,
        "turn",
        return_value=dict(public_runs=records, before="candidate", after="candidate", actions=[]),
    ):
        result = managed.capture_turn(a, {}, None)
    for check in (result["check"], result["artifact_reviews"][0]):
        assert check["test_run"] == sdk["test_run"]
        other = deepcopy(check)
        other["reference"]["test_run"]["environment_hash"] = None
        assert evidence.check_feedback(other)["comparison"] == "unconfirmed"
