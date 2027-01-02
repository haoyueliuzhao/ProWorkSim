from collections import deque
from pathlib import Path
from types import SimpleNamespace
from proworksim_coding import import_probe, reliability
from proworksim_coding.continuation import final_stop


def test_compare_requires_successful_control():
    old = {"base_error": ["error"], "ok": ["loaded"], "timeout": ["loaded"]}
    new = {"base_error": ["error"], "ok": ["error"], "timeout": ["timeout"]}
    assert import_probe.compare(old, new) == {
        "base_error": "inconclusive",
        "ok": "regression",
        "timeout": "inconclusive",
    }
    assert import_probe.module_names(
        ["lib/a/b.py", "src/a/__init__.py", "test/c.py", "../z.py", "x"]
    ) == ["a", "a.b"]


def test_reverted_draft_is_advisory_and_expires():
    t = SimpleNamespace(
        task={"recovery_v385": True, "base_tree": "orig"},
        package={"A": 1},
        current={"A": "orig"},
        events=[
            dict(
                actor="A",
                event_type="candidate_health",
                project_version="orig",
                event_id=9,
                status="reverted",
                previous="draft",
                files=["src.py"],
            )
        ],
    )
    assert "git diff --binary orig draft | git apply -" in import_probe.feedback(t)["note"]
    assert reliability.protect(t, 7 * reliability.TURN)
    t.current["A"] = "new"
    assert not import_probe.feedback(t)
    assert not reliability.protect(t, 7 * reliability.TURN)


def test_decline_is_not_agent_stall():
    assert final_stop(dict(interventions=["declined", "final_choice_no_submission"])) == "declined"
    assert final_stop(dict(interventions=["final_choice_no_submission"])) == "no_submission"
    assert final_stop({}) == "stuck"


def test_last_two_pinned_jobs_reach_third_replica(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "tools/coding_comparison")
    )
    from native_v339 import dispatch_ready

    units = {i: dict(ready_at=2, capacity=3) for i in range(5)}
    jobs = deque([["x", "D0"], ["x", "D+A"]])
    assert [i for i, _ in dispatch_ready(units, {}, jobs, 120, {"x": 2})] == [2, 2]
    assert not jobs
    jobs.append(["y", "D0"])
    assert not list(dispatch_ready(units, {2: 3}, jobs, 120, {"y": 2}))
    assert len(jobs) == 1
