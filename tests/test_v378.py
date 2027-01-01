"""Offline checks for paired analysis, test diagnostics and source verification."""

from pathlib import Path
import pytest


@pytest.fixture
def helpers(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "tools/coding_comparison")
    )
    import analysis_v378

    return analysis_v378


def test_keep_seeds_together(helpers):
    rows = [{"a": [1, 1], "b": [0, 0]}, {"a": [0, 1], "b": [1, 0]}]
    result = helpers.paired(rows, "a", "b")
    assert result["lead"] == result["tie"] == 1
    assert result["effect"] == 0.5 and result["seed_differences"] == [0, 2]
    assert result["task_bootstrap_95"] == [0.0, 1.0]


def test_no_cases_need_a_real_log(helpers, tmp_path):
    assert helpers.diagnose(tmp_path)["cause"] == "unknown"
    log = tmp_path / "stdout.tail"
    log.write_text("--- FAIL: TestInterface (0.31s)")
    assert helpers.diagnose(tmp_path)["cause"] == "go_failed"
    log.write_text("resource temporarily unavailable\nFAIL [build failed]")
    assert helpers.diagnose(tmp_path)["cause"] == "environment"


def test_no_arm_guessing(helpers):
    from review_v377 import screen, FIELDS

    packet = {
        "category": "repair",
        "triggers": ["report"],
        "now": [[7]],
        "prior": [],
        "S": [[7]],
        "next": [],
    }
    card = {k: "bounded" for k in FIELDS}
    card.update(category="repair", public_trigger="report", supporting_events=["S:7"])
    assert screen(packet, card) == "no_current_event"
    card.update(supporting_events=["arm:7"])
    assert screen(packet, card) == "unknown_event"
    card.update(supporting_events=["D0:7"])
    assert screen(packet, card) == "review"
    assert screen(packet, None) == "abstained"
