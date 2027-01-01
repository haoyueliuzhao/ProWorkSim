"""Negative controls for source binding, eligibility, and uncertainty accounting."""

import sys
from pathlib import Path
import pytest
from proworksim_coding.analogues import descriptor, rank, can_offer


@pytest.fixture
def api(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "tools/coding_comparison")
    )
    import inputs_v380 as source
    import eval_v380 as metrics

    return source, metrics


def test_choice_cannot_forge_events(api):
    src, _ = api
    x = src.read(src.PRIOR / "inputs/W09.json")
    options = src.read(src.PRIOR / "typed-options.json")["W09"]
    panel, idx = src.make(x, options)
    assert panel["BEFORE"]["routes"] == options["routes"] and len(options["routes"]) > 8
    assert "after_only" not in panel and len(idx["labels"]) > 1
    assert panel["AFTER"]["h1"]["phase"] == "during_activation"
    valid = dict(src.DEMOS["W06"], observation="h1")
    card = src.compile_card(x, options, valid)
    assert card["source"] == ["D0:560", "D0:561", "D0:568"]
    for bad in [
        dict(valid, source=["D0:42"]),
        dict(valid, observation="D0:123"),
        dict(valid, observation="h9999"),
    ]:
        with pytest.raises(ValueError):
            src.compile_card(x, options, bad)
    from review_v379 import check

    assert check(x, dict(card, basis=card["basis"] + " S:9999")) == "reference"


def test_mixed_decision_is_unknown(api):
    _, metrics = api
    one = {"reason": "fixture", "yes": [1, 2], "unknown": [0]}
    two = {"reason": "fixture", "yes": [2, 4], "unknown": [1]}
    assert metrics.agreement(one, two) == dict(yes=[2], unknown=[0, 1, 4])
    with pytest.raises(ValueError):
        metrics.agreement(one, dict(yes=[51], unknown=[]))
    x = metrics.score(
        {"z": {"predictions": {"c": {"top": [], "display": []}}}},
        {"z": {"yes": [], "unknown": [1]}},
        "c",
    )
    assert x["no_match_accuracy"] is None and x["precision2"] is None


def state():
    return dict(
        facts=["has_time", "candidate"],
        tools=["KEEP", "ROUTE"],
        triggers=["candidate"],
        organization=dict(active={"A": {}}),
        task=dict(requirements={}),
        routable=[],
        evidence=dict(signals=[]),
        artifact=dict(tree="t"),
        owner_known=[],
        recent=dict(A=dict(status="new_result", steps=0, edits=1)),
    )


def test_structural_constraints_dominate_neighbor_votes():
    s = state()
    desc = descriptor(s)
    assert "owner_active" in desc[0] and "owner_active" not in s["facts"]
    ok = dict(trigger="candidate", operation="KEEP", requires=["owner_active"])
    bad = [
        dict(ok, requires=["awaiting_peer"]),
        dict(ok, operation="ROUTE"),
        dict(ok, operation="ADD_MEMBER"),
        dict(ok, trigger="start"),
    ]
    for c in bad:
        assert not can_offer(c, s, desc[0])
    peers = [("X", desc, set(range(5)), set())]
    for mode in ["frequency", "cases"]:
        assert rank([ok, *bad], s, peers, [], mode)["display"] == [0]
        assert not rank([ok], s, peers, [("t", [0])], mode)["display"]
        assert not rank([ok], s, [], [], mode)["display"]


def test_predictions_never_see_their_own_repo(api):
    src, _ = api
    pred = src.read(src.ART / "predictions.json")
    refs = src.read(src.OLD / "queries.json") | src.read(src.OLD / "additional.json")
    repo = {v["iid"]: v["repo"] for v in pred.values()}
    assert len(repo) == 30 and len(refs) == 120
    for v in pred.values():
        assert v["n_reference"] == sum(repo[x["iid"]] != v["repo"] for x in refs.values())
        assert all(
            (v["arm"], v["iid"], v["window"]) != (x["arm"], x["iid"], x["window"])
            for x in refs.values()
        )


def test_no_repeat_without_material_change():
    from proworksim_coding.analogues import display_on_change

    s = state()
    seen = set()
    raw = {"top": [3], "display": [3]}
    assert display_on_change(raw, s, seen)["display"] == [3]
    s["recent"]["A"]["steps"] += 5
    assert display_on_change(raw, s, seen)["display"] == []
    s["owner_known"] = [dict(id="F2", tree="t")]
    assert display_on_change(raw, s, seen)["display"] == [3]
    assert raw["display"] == [3]


def test_later_queries_disjoint(api):
    src, _ = api
    first = src.read(src.ART / "predictions.json")
    second = src.read(src.ART / "predictions-next.json")
    key = lambda v: (v["iid"], v["arm"], v["window"])
    assert {key(x) for x in first.values()}.isdisjoint(key(x) for x in second.values())
    assert {x["iid"] for x in first.values()} == {x["iid"] for x in second.values()}


def test_writer_vocabulary_and_warnings(api):
    from semantics_v380 import present, flags, LABEL

    raw = {"BEFORE": {"facts": ["solo", "owner_changed"]}}
    new = present(raw)
    assert new["BEFORE"]["facts"] == ["solo", LABEL] and new["BEFORE"]["delivery_owner"] == "A"
    assert "owner_changed" in raw["BEFORE"]["facts"]
    card = dict(
        action="KEEP",
        advice="Recruit another worker to investigate.",
        preconditions=["owner_changed"],
        situation="Ownership changed.",
    )
    assert len(flags(card)) == 2
    assert not flags(dict(card, action="ADD_MEMBER", situation="The owner's code changed."))


def test_trigger_diversity_only_changes_display(api):
    _, m = api
    pred = {"w": {"predictions": {"hybrid": dict(top=[1, 2, 3], display=[1, 4])}}}
    row = m.score(pred, {"w": dict(yes=[4], unknown=[])}, "hybrid")
    assert row["recall3"] == 0 and row["precision2"] == 0.5
