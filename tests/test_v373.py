from proworksim_coding import evidence as e, independence, worker
from proworksim_coding.closure import receipt


def test_comparison_requires_content_image_and_cases():
    def row(status, tree):
        return dict(
            tree=tree,
            invocation="same",
            status=status,
            tests=1,
            failures=int(status == "failed"),
            test_run=dict(
                status="assertion_failed" if status == "failed" else "passed",
                test_hash="abc",
                environment_hash="env",
                test_target="x",
            ),
        )

    r = row("passed", "new")
    r.update(
        reference=row("failed", "old"),
        method="compare",
        event_type="check_result",
        actor="A",
        project_version="new",
        event_id=1,
    )
    assert e.check_feedback(r)["comparison"] == "failed_to_passed"
    assert receipt(r, "old")["signal"] == "failed_to_passed"
    for k, v in [
        ("environment_hash", "other"),
        ("test_hash", "other"),
        ("test_target", "y"),
        ("status", "import_error"),
    ]:
        x = dict(r, reference=dict(r["reference"], test_run={**r["reference"]["test_run"], k: v}))
        assert e.check_feedback(x)["comparison"] == "unconfirmed"
        assert receipt(x, "old")["signal"] == "single"
    for status, expected in [
        ("passed", "zero_collected"),
        ("no_cases", "zero_collected"),
        ("invalid_target", "target_not_found"),
        ("runner_error", "runner_error"),
        ("timeout", "timeout"),
    ]:
        assert e.verification_outcome(dict(status=status, tests=0)) == expected
    assert (
        e.verification_outcome(dict(status="failed", tests=2, import_issue={"module": "x"}))
        == "import_error"
    )


def test_inspection():
    r = dict(
        inspection_inputs=[("terminal", "ls")],
        initial_observation=[dict(tool="terminal", exit_code=0, output="files")],
    )
    assert not independence.observed_content(r)
    r["inspection_inputs"] = [("terminal", "cat file.py")]
    assert independence.observed_content(r)
    r["initial_observation"][0]["terminal_busy"] = True
    assert not independence.observed_content(r)
    assert not independence.observed_content(dict(view_attempt="missing.py"))


def test_stop():
    for reason, body, want in [
        ("stop", {}, True),
        ("length", {}, False),
        ("stop", {"refusal": "no"}, False),
        ("stop", {"tool_calls": [{}]}, False),
    ]:
        assert worker.plain_stop(dict(choices=[dict(finish_reason=reason, message=body)])) == want
