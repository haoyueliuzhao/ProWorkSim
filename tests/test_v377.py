"""G2 must isolate the two advice libraries and never widen the pool's toolbox."""

import sys
from pathlib import Path
from proworksim_coding.advice import transfer


def card(k, kind="report"):
    return dict(
        id=k,
        trigger=kind,
        action="consider handoff " + k,
        expected="receipt",
        recipient="A",
        latest_useful_stage="pre-integration",
        unless="already handled",
        private="unpublished audit",
    )


def test_osa_visible_only_once():
    cards = [card("x"), card("y"), card("z", "candidate"), card("q", "patch")]
    triggers = [dict(kind=k, event=i) for i, k in enumerate(["report", "candidate", "patch"], 1)]
    a, s = transfer(cards, triggers, [])
    assert (
        len(a) == 2
        and {x["trigger"] for x in a} == {"report", "candidate"}
        and all("private" not in x for x in a)
    )
    history = [dict(**s, experience_ids=[x["id"] for x in a])]
    assert not transfer(cards, triggers[:2], history)[0]
    b, _ = transfer(cards, [dict(kind="report", event=5)], history)
    assert len(b) == 1 and b[0]["id"] != a[0]["id"]
    assert transfer(cards, [dict(kind="completion", event=6)], history)[0] == []


def test_balanced_jobs(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "tools/coding_comparison")
    )
    from native_v377 import jobs, ARMS, SEEDS

    roster = list(map(str, range(30)))
    episodes = jobs(roster)
    assert len(episodes) == 180 and episodes == jobs(roster)
    assert {tuple(x) for x in episodes} == {
        (i, f"{a}-{s}") for i in roster for a in ARMS for s in SEEDS
    }
    for b in range(0, len(episodes), len(ARMS)):
        assert len({i for i, _ in episodes[b : b + len(ARMS)]}) == 1
        assert len({a.split("-")[1] for _, a in episodes[b : b + len(ARMS)]}) == 1
