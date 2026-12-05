import json
from pathlib import Path
from copy import deepcopy
import pytest
from proworksim import software_organization_reference_packet as ref


def test_review_packets_hide_candidates_then_bind_both_ballots():
    state = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "artifacts/osa-pattern-index-v287/v288/states/1.json"
        ).read_text()
    )
    packet = ref.need_packet(state)
    assert "options" not in packet and "candidates" not in packet["evidence"]
    ballot = dict(
        site=packet["site"],
        verdict="unknown",
        needs=[],
        reason="Snapshot lacks evidence of sustained impact.",
    )
    a = ref.seal_need(packet, "codex", ballot)
    with pytest.raises(ValueError):
        ref.choice_packet(state, {"codex": a}, "codex")
    b = ref.seal_need(
        packet,
        "deepseek",
        dict(
            ballot,
            verdict="no_observed_need",
            reason="Incumbent still has an accessible public next step.",
        ),
    )
    locks = {"codex": a, "deepseek": b}
    second = ref.choice_packet(state, locks, "codex")
    assert second["own_frozen_need"] == ballot and second["options"]["KEEP"]["operations"] == []
    assert b["ballot"]["reason"] not in str(second)
    with pytest.raises(ValueError):
        ref.validate_choice(
            second,
            dict(site=packet["site"], option="KEEP", verdict="applicable", reason="no action"),
        )
    altered = deepcopy(locks)
    altered["deepseek"]["ballot"]["reason"] = "different"
    with pytest.raises(ValueError):
        ref.choice_packet(state, altered, "codex")
