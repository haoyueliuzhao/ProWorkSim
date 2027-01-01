"""Regression and concurrency controls. No calls to models, images or remote APIs."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import pytest
from proworksim_coding import pool
from proworksim_coding.temporal import Timeline
from proworksim_coding.lesson_contract import compile_lesson, catalog
from proworksim_coding.recall import Hybrid, marker


def ready():
    t = Timeline(
        dict(
            base_tree="base",
            gap_assignment=True,
            requirements={"R1": "public"},
            pool="D",
            flow=True,
        )
    )
    pool.opening(t)
    n = t.emit("decision_window", "controller")
    return (
        t,
        pool.Pool(),
        defaultdict(list),
        {},
        dict(
            source=n,
            request="u",
            expected_stamp=pool.organization_stamp(t),
            expected_tail=len(t.events),
        ),
    )


def test_idempotent_concurrent_redelivery():
    t, c, i, m, meta = ready()
    add = dict(assignments=[dict(job="boundary", need="independent", input_case="issue")])
    with ThreadPoolExecutor(2) as p:
        calls = list(
            p.map(lambda _: c.commit_operation(t, i, m, "ADD_MEMBER", add, meta, 5000000), [1, 2])
        )
    assert calls == ["ADD_MEMBER"] * 2 and set(t.package) == {"A", "B"}
    assert sum(e["event_type"] == "organization_result" for e in t.events) == 1
    n = len(t.events)
    for changed in [meta, dict(meta, request="v")]:
        with pytest.raises(pool.ObsoleteDecision):
            c.commit_operation(t, i, m, "KEEP", {}, changed, 5000000)
    assert len(t.events) == n


@pytest.mark.parametrize("change", ["org", "tree", "parked", "event"])
def test_freshness(change):
    t, c, i, m, meta = ready()
    if change == "org":
        t.graph_version += 1
    if change == "tree":
        t.current["A"] = "new"
    if change == "parked":
        t.parked["B"] = {"until": "report"}
    if change == "event":
        t.emit("action", "A")
    old = deepcopy(vars(t))
    with pytest.raises(pool.ObsoleteDecision):
        c.commit_operation(t, i, m, "KEEP", {}, meta, 5000000)
    assert old == vars(t)


def test_observed_is_not_recommended():
    b = dict(
        tools=["KEEP", "ADD_MEMBER"],
        facts=["solo"],
        triggers=["start"],
        owner_assignment_changed=False,
    )
    packet = dict(BEFORE=b, DECISION=dict(observed_operation="KEEP"), AFTER={"h1": {}})
    refs = dict(actor="D0:3", result="D0:4", labels={"h1": "D0:7"})
    x = dict(
        trigger="start",
        preconditions=["solo"],
        observation="h1",
        recommended_operation="ADD_MEMBER",
        gap="separate failure path",
        expected="counterexample",
        unless="same probe",
        risk="overlap",
    )
    c = compile_lesson(packet, refs, x)
    assert (
        c["observed_operation"] == "KEEP"
        and c["operation"] == "ADD_MEMBER"
        and c["source"] == ["D0:3", "D0:4", "D0:7"]
    )
    assert compile_lesson(packet, refs, None) is None
    for bad in [
        dict(observed_operation="END"),
        dict(observation="h9"),
        dict(gap="ownership changed"),
        dict(expected="Add another member"),
        dict(recommended_operation="END"),
        dict(trigger="unknown"),
    ]:
        with pytest.raises(ValueError):
            compile_lesson(packet, refs, dict(x, **bad))
    assert compile_lesson(packet, refs, dict(x, expected="a new owner checkpoint"))


def test_library_review_gate():
    base = dict(
        version=1, id="c", source=["e"], card_sha="sha", feedback="review", reason="verified"
    )
    log = [dict(base, state="draft"), dict(base, state="quarantined")]
    for bad in [
        dict(state="active"),
        dict(state="validated", votes=[True, False]),
        dict(state="validated", votes=[True, True], card_sha="other"),
    ]:
        with pytest.raises(ValueError):
            catalog(log + [dict(base, **bad)])
    log.append(dict(base, state="validated", votes=[True, True]))
    with pytest.raises(ValueError):
        catalog(log + [dict(base, state="active")])
    log.append(dict(base, state="active", release_id="signed-1"))
    assert catalog(log)["c"]["state"] == "active"
    log.append(dict(base, state="deprecated", feedback="scope", reason="unsupported"))
    with pytest.raises(ValueError):
        catalog(log + [dict(base, state="active", release_id="x")])
    assert catalog(log + [dict(base, state="draft", version=2)])["c"]["state"] == "draft"


def test_state_and_missing_preconditions():
    s = dict(
        facts=["candidate", "peers"],
        triggers=["candidate"],
        tools=["ROUTE", "KEEP"],
        routable=[],
        organization=dict(active={"A": {}, "B": {}}, pending=[]),
        recent={"A": dict(status="new_result", steps=0, edits=1)},
        artifact=dict(tree="x", candidate="V1"),
        owner_known=[],
        evidence=dict(signals=[]),
        task=dict(issue="candidate", requirements={}),
    )
    c = dict(
        id="X",
        action="candidate review",
        expected="verdict",
        trigger="candidate",
        requires=["candidate"],
        operation="ROUTE",
    )
    assert not Hybrid([c]).propose(s, "hybrid", [], set())["display"]
    h = Hybrid([dict(c, operation="KEEP")])
    assert h.propose(s, "hybrid", [], set())["display"] == [0]
    seen = {(0, marker(s))}
    assert not h.propose(s, "hybrid", [], seen)["display"]
    s["recent"]["A"]["steps"] += 3
    assert not h.propose(s, "hybrid", [], seen)["display"]
    s["owner_known"].append(dict(id="F1", tree="x"))
    assert h.propose(s, "hybrid", [], seen)["display"] == [0]
    assert not Hybrid([dict(c, operation="KEEP", requires=["awaiting_peer"])]).propose(
        s, "hybrid", [], set()
    )["display"]


def test_same_paused_scope_is_not_new(monkeypatch):
    from pathlib import Path
    import json

    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "tools/coding_comparison")
    )
    from pairs_v381 import accepted

    state = dict(
        owner_tree="current",
        members={
            "D": dict(
                status=dict(until="candidate"),
                task=dict(focus="verification", input_case="R1", basis_tree="current"),
            )
        },
    )
    name = "REVISE_ASSIGNMENT"
    request = dict(
        tools=[dict(function=dict(name=name, parameters={"type": "object"}))],
        messages=[{}, dict(content=json.dumps(state))],
    )
    args = dict(member="D", job="verification", input_case="R1")

    def test_scope():
        fn = dict(name=name, arguments=json.dumps(args))
        return accepted(
            request,
            dict(
                choices=[
                    dict(finish_reason="tool_calls", message=dict(tool_calls=[dict(function=fn)]))
                ]
            ),
        )[0]

    assert test_scope() == "duplicate"
    args["input_case"] = "R2"
    assert test_scope() == "valid"
