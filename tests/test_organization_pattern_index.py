from copy import deepcopy
import pytest
from proworksim import software_organization_pattern_index as m


def test_dimensions_order_and_false_combination():
    a = dict(dimension="D3", operation="LINK", member="one", peer="two", task="p")
    b = dict(dimension="D7", operation="TURN", member="two")

    def offer(ops):
        return dict(base_version=5, target_version=5 + len(ops), operations=ops)

    s = dict(
        organization_graph={"version": 5},
        candidates={"offer": offer([a, b, a]), "link": offer([a]), "turn": offer([b])},
    )
    weights = m.vector([a, b, a])
    assert list(weights) == list(m.DIMS) and weights["D3"]["positions"] == [0, 2]
    assert not weights["D6"]["changed"]
    with pytest.raises(ValueError):
        m.compose(s, "turn", "link")
    with pytest.raises(ValueError):
        m.compose(s, "KEEP", "turn")
    with pytest.raises(ValueError):
        m.bind(s, "missing")
    s["candidates"]["both"] = offer([a, b])
    assert m.compose(s, "link", "turn")["choice"] == "both"
    s["organization_graph"]["version"] = 6
    with pytest.raises(ValueError):
        m.bind(s, "both")


def test_same_case_not_double_counted_and_no_automatic_promotion():
    b = dict(
        id="w1",
        stage="response",
        state={"tags": ["diagnosis"]},
        family="diagnosis",
        operations=[dict(operation="ROLE", dimension="D1", role="diagnose")],
        actual=dict(formed=False, adopted=None, verified=None),
        dimensions=m.vector([dict(operation="ROLE", dimension="D1")]),
        task="one",
        repo="r",
    )
    second = dict(deepcopy(b), id="w2", task="two", repo="other")
    bank, edges = m.patterns([b, second])
    p = next(iter(bank.values()))
    assert (
        p["sources"] == ["w1", "w2"]
        and p["effect"] == "unknown"
        and p["maturity"] == "multi_task_hypothesis"
    )
    assert len([e for e in edges if e[1] == "CONTRADICTS"]) == 2
    different = dict(second, id="w3", state={"tags": ["observed_pass"]})
    bank, _ = m.patterns([b, different])
    assert len(bank) == 2
