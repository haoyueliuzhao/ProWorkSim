"""Recalculate two example outputs from accepted v256.3 plans without running model code."""

from fractions import Fraction
import json
from math import comb
from pathlib import Path


ART = Path(__file__).resolve().parents[2] / "artifacts/osa-verification-v256-3"


def main():
    results = json.loads((ART / "results.json").read_bytes())
    permutation = results["sympy__sympy-12481"]["B"][0]
    clusters = results["scikit-learn__scikit-learn-10844"]["B"][2]
    assert permutation["valid"] and clusters["valid"]

    plan = permutation["answer"]["work_plan"]
    assert "[[0,1],[0,2],[1,3]]" in plan["public_input"]
    assert "(0,1)(2,3)" in plan["expected_result"]
    mapping = list(range(4))
    for a, b in [(0, 1), (0, 2), (1, 3)]:
        mapping = [b if p == a else a if p == b else p for p in mapping]

    plan = clusters["answer"]["work_plan"]
    assert "[0]*50000 + [1]*50000" in plan["public_input"]
    assert "[0]*25000 + [1]*25000 + [0]*25000 + [1]*25000" in plan["public_input"]
    assert "1.0 for a perfect partition" in plan["expected_result"]
    # The two labelings have identical margins, so sqrt(P * P) is exactly P.
    within_both = 4 * comb(25000, 2)
    within_either_labeling = 2 * comb(50000, 2)
    score = Fraction(within_both, within_either_labeling)

    data = {
        "scope": "Two post hoc arithmetic checks on accepted plans; no Worker execution or official scoring.",
        "cases": [
            {
                "task": "sympy__sympy-12481", "arm": "B", "rep": 1,
                "response_id": permutation["usage"]["provider_response_id"],
                "input_cycles_in_issue_order": [[0, 1], [0, 2], [1, 3]],
                "actual_images_of_0_1_2_3": mapping,
                "images_implied_by_claimed_cycles": [1, 0, 3, 2],
                "matches_claimed_cycles": mapping == [1, 0, 3, 2],
            },
            {
                "task": "scikit-learn__scikit-learn-10844", "arm": "B", "rep": 3,
                "response_id": clusters["usage"]["provider_response_id"],
                "contingency_for_literal_example": [[25000, 25000], [25000, 25000]],
                "pairs_in_both": within_both, "pairs_in_each": within_either_labeling,
                "score_for_literal_example": str(score),
                "stated_expectation_for_a_perfect_partition": 1.0,
                "literal_example_is_a_perfect_partition": score == 1,
            },
        ],
    }
    (ART / "oracle-spot-checks.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    main()
