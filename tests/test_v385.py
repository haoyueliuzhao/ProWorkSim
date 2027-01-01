"""Version-bound evidence and live decision schema. No inference or benchmark credentials."""

from pathlib import Path
from copy import deepcopy
import json, re
import pytest
from proworksim_coding import pool, collaboration
from proworksim_coding.temporal import Timeline
from proworksim_coding.public_scopes import excerpts
from pydantic import ValidationError

ART = Path(__file__).resolve().parents[1] / "artifacts/local-v385"


def team():
    t = Timeline(
        dict(
            instance_id="fixture",
            base_tree="v1",
            requirement="public",
            issue="The old client must preserve defaults for an empty query. The importer should identify the originating input field.",
            requirements={
                "R1": "The old client must preserve defaults for an empty query.",
                "R2": "The importer should identify the originating input field.",
            },
            pool="D",
            four_views=True,
            gap_assignment=True,
            evidence_contract=True,
            flow=True,
            restart=True,
            team_tokens=5000000,
        )
    )
    pool.opening(t)
    return t


def spec(ref="R1", question="What happens at the public entry with empty input?"):
    return dict(job="entrypoint", input_case=ref, question=question, need="independent")


def test_typed_organization():
    t = team()
    menu = pool.registry(t, 5000000)
    payload = pool.wire(menu, dict(evidence_contract="v385"))
    names = set(
        re.findall(
            r"\b(?:ADD_MEMBER|REVISE_ASSIGNMENT|RESUME|PAUSE|END|ROUTE|KEEP|FOCUS_OWNER)\b",
            payload["messages"][0]["content"],
        )
    )
    assert names == set(menu) == {"KEEP", "ADD_MEMBER"}
    args = spec()
    with pytest.raises(ValidationError):
        menu["ADD_MEMBER"].schema.model_validate(
            dict(assignments=[{k: x for k, x in args.items() if k != "question"}])
        )
    work, _ = pool.add(t, dict(assignments=[args]))
    t.graph(pool.compile_plan(t, work), 2)
    view = pool.assignment_view(t, "B")
    assert (
        view["target_version"] == "v1"
        and view["question"] == args["question"]
        and view["expected_evidence"]
    )
    with pytest.raises(ValueError):
        pool.add(t, dict(assignments=[spec("R2")]))
    extra, _ = pool.add(
        t, dict(assignments=[spec(question="Which consumer changes behavior with whitespace?")])
    )
    assert extra["B"]["gap_id"] != extra["C"]["gap_id"]
    with pytest.raises(ValueError):
        pool.make_spec(t, spec(question="Run a unit test on the importer."))


def test_history_is_not_current_evidence():
    t = team()
    cards = json.loads((ART / "astra.json").read_text())
    d = pool.context(t, pool.triggers(t, 5000000), 5000000)
    d.update(pending_returns=[], candidate_current=False)
    menu = pool.registry(t, 5000000)
    before = deepcopy(d)
    items, meta = collaboration.select(cards, d, menu, t.events)
    assert items and before == d
    t.emit("decision_window", "controller", experience_ids=[c["id"] for c in items], **meta)
    assert not collaboration.select(cards, d, menu, t.events)[0]
    del menu["ADD_MEMBER"]
    assert collaboration.select(cards, d, menu, t.events)[1]["advice_invalidated"]
    staged = dict(trigger="candidate", requires=["candidate"], operation="KEEP")
    s = dict(
        tools=["KEEP"],
        triggers=["candidate"],
        facts=["candidate"],
        artifact=dict(candidate="V1"),
        current_candidate=True,
    )
    assert collaboration.eligible(staged, s)
    assert not collaboration.eligible(staged, dict(s, current_candidate=False))
    assert not collaboration.eligible(staged, dict(s, facts=["candidate", "current_check"]))
    assert not collaboration.eligible(staged, dict(s, facts=["candidate", "open_failure"]))


def test_panel():
    cfg = json.loads((ART / "pilot.json").read_text())
    assert len(cfg["pro"]) == 10
    assert {(iid, arm + "-38501") for iid in cfg["pro"] for arm in ("S", "D0", "D+A")} == set(
        map(tuple, cfg["jobs"])
    )
    assert cfg["cap"] == 5_000_000 and not cfg["api"] and not cfg["cn"]


def test_only_verified_adoption_and_balanced_feedback(monkeypatch):
    monkeypatch.syspath_prepend(str(ART.parents[1] / "tools/coding_comparison"))
    from observe_v385 import reviewed
    from feedback_v385 import select, STRATA
    import collections

    data = dict(
        assigned={"P2": dict(complete=True)},
        owner_actions=[10, 13],
        findings=[
            dict(
                ref="F1",
                assignment="P2",
                independent_start=True,
                presented=12,
                applied=[],
                version_tests=[19],
            )
        ],
    )
    row = dict(
        kind="corroboration",
        refs=["F1"],
        reason="distinct public entry",
        supported=True,
        independent=True,
    )
    assert reviewed(data, [row])["adopted"] == 0
    assert reviewed(data, [dict(row, confirmed_use=13, verification=19)])["verified"] == 1
    assert reviewed(data, [dict(row, confirmed_use=13, verification=14)])["verified"] == 0
    with pytest.raises(AssertionError):
        reviewed(data, [dict(row, confirmed_use=10)])
    with pytest.raises(AssertionError):
        reviewed(data, [row, row])
    options = [
        dict(
            case=str(i),
            arm="D+A",
            window=n,
            displayed=["C1"],
            data={"BEFORE": {"triggers": sorted(tags)}},
        )
        for i in range(10)
        for n, tags in enumerate(STRATA.values())
    ]
    selected = select(options)
    assert (
        len(selected) == 48 and max(collections.Counter(r["case"] for r in selected).values()) <= 6
    )


def test_writer_reviews_disagree_on_facts(monkeypatch):
    monkeypatch.syspath_prepend(str(ART.parents[1] / "tools/coding_comparison"))
    from review_v385 import compare, FIELDS

    v = dict(scores=dict.fromkeys(FIELDS, 2), safe=True, reason="linked observation")
    low = dict(v, scores=dict(v["scores"], facts=1))
    accepted, ties = compare({"A": {}, "B": {}}, {"A": v, "B": low}, {"A": low, "B": low})
    assert set(ties) == {"A"} and accepted == {"B": False}
