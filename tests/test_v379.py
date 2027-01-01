"""Offline negative controls for the G2-R engineering gate."""

from collections import defaultdict
from copy import deepcopy
from types import SimpleNamespace
from pathlib import Path
import json, pytest
from proworksim_coding import pool
from proworksim_coding.temporal import Timeline
from proworksim_coding.transfer_r2 import Ranker
from proworksim_coding.experience import digest
from proworksim_coding.lesson_revisions import snapshot, serve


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
    return t, pool.Pool(), defaultdict(list), {}


def test_late_failure_cannot_publish_a_partial_graph(monkeypatch):
    t, c, i, n = ready()
    saved = deepcopy(vars(t))

    def fail(t, i, n, *args):
        t.graph_version += 1
        t.emit("partner_decision", "OSA", status="accepted")
        i["A"].append("invalid")
        n["A"] = "changed"
        raise ValueError("bad delivery")

    monkeypatch.setattr(c, "activate", fail)
    with pytest.raises(ValueError, match="bad delivery"):
        c.commit_operation(t, i, n, "KEEP", {}, dict(), 5000000)
    assert vars(t) == saved and not n and not i


def test_bad_reference_duplicate_job_and_stale_budget():
    t, c, i, n = ready()
    before = deepcopy(vars(t))
    a = dict(job="boundary", need="independent", input_case="issue")
    for name, args, left in [
        ("ADD_MEMBER", dict(assignments=[a, a]), 5000000),
        ("ADD_MEMBER", dict(assignments=[a]), 1),
        ("ROUTE", dict(delivery="B:F1"), 5000000),
        ("REVISE_ASSIGNMENT", dict(a, member="C"), 5000000),
        ("ADD_MEMBER", dict(assignments=[dict(a, input_case="R999")]), 5000000),
    ]:
        with pytest.raises(ValueError):
            c.commit_operation(t, i, n, name, args, {}, left)
        assert vars(t) == before
    c.commit_operation(t, i, n, "ADD_MEMBER", dict(assignments=[a]), {}, 5000000)
    assert "B" in t.package and t.events[-1]["status"] == "activated"
    with pytest.raises(ValueError):
        c.commit_operation(t, i, n, "REVISE_ASSIGNMENT", dict(a, member="B"), {}, 5000000)


@pytest.mark.parametrize("wrong", [[], ["KEEP", "KEEP"], ["ROUTE"], ["KEEP"]])
def test_controller_recovery(monkeypatch, wrong):
    t, c, i, n = ready()
    c.runtime = ({}, i, n, set())
    t.task["pool_protocol"] = "test"
    monkeypatch.setattr(pool, "triggers", lambda *_: {"start": dict(kind="start", event=1)})
    monkeypatch.setattr(pool.reliability, "protect", lambda *_: False)
    monkeypatch.setattr(pool, "context", lambda *_: dict(progress_view={"source_key": "x"}))
    monkeypatch.setattr(pool.retrieval, "conditions", lambda *_: {})
    monkeypatch.setattr(pool.stage_prompt, "trace", lambda *_: {})

    class Model:
        remaining = 5000000
        errors = []

        def __call__(self, m, w):
            data = json.loads(w["messages"][1]["content"])
            self.errors.append(data.get("correction"))
            calls = [
                dict(
                    function=dict(
                        name=k,
                        arguments='{"reason":"a","reason":"b"}' if len(self.errors) == 1 else "{}",
                    )
                )
                for k in (wrong if len(self.errors) == 1 else ["KEEP"])
            ]
            return dict(choices=[dict(message=dict(tool_calls=calls))])

    model = Model()
    assert c.assess(t, model) == "KEEP"
    assert len(model.errors) == 2 and model.errors[1]
    assert [e["status"] for e in t.events if e["event_type"] == "partner_decision"] == [
        "invalid",
        "accepted",
    ]
    assert t.events[-1]["status"] == "kept"


def test_conditions_dominate_similarity():
    card = dict(
        id="k",
        trigger="no_new_product",
        operation="KEEP",
        requires=["active_return", "awaiting_peer", "has_time"],
        action="peer",
        expected="return",
        recipient="A",
        unless="no time",
        latest_useful_stage="before",
    )
    s = dict(
        task=dict(issue="peer return", requirements={}),
        triggers=["no_new_product"],
        tools=["KEEP"],
        organization=dict(active={}),
        facts=card["requires"],
        evidence=dict(signals=[]),
        artifact=dict(tree="old"),
    )
    for contextual in (False, True):
        rank = Ranker([card], contextual=contextual)
        assert len(rank.retrieve(s, [])[0]) == 1
        assert not rank.retrieve(s, [dict(experience_ids=["k"])])[0]
        for k in s["facts"]:
            assert not rank.retrieve(dict(s, facts=[v for v in s["facts"] if v != k]), [])[0]
        assert not rank.retrieve(dict(s, tools=[]), [])[0]


def test_incremental_library():
    card = dict(action="consider waiting")
    proof = {k: dict(confirmed=True, task=k, card_digest=digest(card)) for k in "ab"}
    edits = [dict(id=k, op="add", revision=1, review=k, card=card, reason="verified") for k in "ab"]
    edits.append(dict(edits[0], op="merge", revision=2, merge=["b"], parents={"b": 1}))
    assert len(serve(snapshot(edits, proof), "new")) == 1
    edits.append(dict(id="a", op="demote", revision=3, reason="outdated"))
    assert serve(snapshot(edits, proof), "new") == []
    edits.append(dict(id="a", op="expire", revision=4, reason="review"))
    with pytest.raises(ValueError):
        serve(snapshot(edits, proof), "b")
    with pytest.raises(ValueError):
        snapshot(edits + [edits[0]], proof)
    with pytest.raises(ValueError):
        snapshot([dict(edits[0], card={})], proof)


def test_independent_outcomes(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "tools/coding_comparison")
    )
    from links_v379 import classify

    term = dict(finished=False, termination="stuck")
    for text, cause in [
        ("", "unknown"),
        ("AssertionError", "test_failure"),
        ("dial tcp", "runner_signal"),
        ("[build failed]", "compilation"),
        ("E   ImportError: missing", "load_or_runtime"),
    ]:
        row = classify(dict(resolved=False, parsed=0), text, term)
        assert row["result"] == cause and not row["submitted"]
    assert classify(dict(resolved=True), "", term)["result"] == "pass"
