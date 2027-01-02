import json
from types import SimpleNamespace as NS
import pytest
from proworksim_coding import investigation as inv, run_evidence as ev, pool


def test_delayed_review():
    t = NS(task={"core387": True}, events=[])
    pending = {
        "k": dict(kind="check", member="A"),
        "b": dict(kind="check", member="B"),
        "c": dict(kind="closing", member="A"),
    }
    assert list(inv.late_window(t, pending, 300, 100)) == ["k"]
    assert not inv.late_window(t, pending, 299, 100)
    t.events.append(dict(event_type="decision_window", reserved_review=True))
    assert not inv.late_window(t, pending, 400, 100)


def test_distinct():
    c = dict(question="What is observable?", expected_evidence="Source or test")
    with pytest.raises(ValueError):
        inv.bind(c, dict(distinction=c["question"]))
    inv.bind(c, dict(distinction="Observe empty versus multiple inputs."))
    assert "empty" in c["expected_evidence"] and "No patch" in c["done_condition"]
    assert (
        inv.DIRECTIVE
        in pool.wire({}, dict(graph_revision=1, evidence_contract=True, investigation_policy=True))[
            "messages"
        ][0]["content"]
    )


def test_feed():
    t = NS(package=["A", "B"], events=[dict(event_type="action", actor="B")])
    obs = dict(
        actor="A",
        event_type="test_run",
        project_version="v",
        status="FAILED",
        work_package="a",
        claim="private",
    )
    t.events.extend(dict(obs, event_id=i) for i in [1, 2])
    assert [e["event"] for e in inv.feed(t, "B")] == [2]
    assert "private" not in json.dumps(inv.feed(t, "B"))
    t.events.append(dict(event_type="action", actor="B"))
    assert not inv.feed(t, "B")


def test_probe_not_suite(tmp_path):
    t = NS(task=dict(core387=True, run_id="r"), last_action={"A": 1})
    seen = []
    t.emit = lambda k, *a, **kw: seen.append(k)
    row = dict(
        command="python -c 'print(42)'",
        command_id="a" * 32,
        pty="42",
        exit_code=0,
        started=1,
        ended=3,
        cwd="/app",
        reports=[],
    )
    r = dict(
        before="v",
        after="v",
        commands386=[row],
        actions=["terminal"],
        check={"status": "unconfirmed_probe"},
    )
    ev.observe(t, "A", r, tmp_path)
    ev.record(t, "A", r)
    assert seen == ["command_run", "terminal_probe"]
    row.update(command="pytest", pty="5 passed in 1.00s", command_id="b" * 32)
    ev.observe(t, "A", r, tmp_path)
    assert row["observation"]["status"] == "UNKNOWN"
