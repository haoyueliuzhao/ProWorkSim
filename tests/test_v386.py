import pytest
from types import SimpleNamespace
from proworksim_coding.run_evidence import adapt, view
from proworksim_coding import pool, collaboration


@pytest.mark.parametrize(
    "cmd,body,rc,expected",
    [
        ("cd /app && python3 -m pytest tests -q", "5 passed in 0.07s", 0, "PASSED"),
        ("pytest -q | head", "1 passed in 0.13s", 0, "UNKNOWN"),
        ("pytest -q | head", "FAILED tests/a.py::x\n1 failed in 0.13s", 0, "FAILED"),
        ("pytest", "no tests ran", 5, "UNKNOWN"),
        ("pytest", "ERROR collecting tests/a.py", 2, "COLLECTION_ERROR"),
        ("python -m unittest", "Ran 3 tests in 0.03s\n\nOK", 0, "PASSED"),
        ("npm test", "Tests: 2 failed, 1 passed, 3 total", 1, "FAILED"),
        ("npm test", "npm error Missing script: test", 1, "ENV_ERROR"),
        ("npm test", "unrecognized noise", 0, "UNKNOWN"),
        ("echo pytest", "4 passed in 0.03s", 0, "UNKNOWN"),
        ("timeout 4 pytest", "", 124, "TIMEOUT"),
        ("pytest", "is NOT executed", 1, "BLOCKED"),
        ("pytest", "still running", -1, "RUNNING"),
        ("git stash && pytest", "4 passed in 0.1s", 0, "UNKNOWN"),
    ],
)
def test_adapter(cmd, body, rc, expected):
    assert adapt(dict(command=cmd, pty=body, exit_code=rc), "a", "a")["status"] == expected


def test_no_duplicate_or_stale_failure():
    row = adapt(
        dict(command="pytest", pty="a.py::t FAILED\nFAILED a.py::t\n1 failed in 1.0s", exit_code=1),
        "a",
        "a",
    )
    assert row["failed"] == 1
    t = SimpleNamespace(
        events=[dict(row, event_type="test_run", actor="A", event_id=4, project_version="a")],
        current={"A": "a"},
    )
    assert view(t) == view(t, "OSA") and view(t)["failure_signals"] == 1
    t.current["A"] = "b"
    assert not view(t)["failure_signals"] and not view(t)["recent"][0]["same_tree"]


def test_fixed_instruction_menu():
    a = pool.wire({}, {"evidence_contract": "v385", "graph_revision": 100})
    assert a["messages"][0]["content"] == collaboration.PROMPT
