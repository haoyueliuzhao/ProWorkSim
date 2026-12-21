"""Selection must be blind to official grades and repeated seeds stay task clustered."""

from pathlib import Path
import sys
from types import SimpleNamespace
from unittest import TestCase

from proworksim_coding.reliability import TURN, protect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
from native_v356 import pick  # noqa: E402
from measure_v356 import outcomes, paired, summarize  # noqa: E402


class Baselines(TestCase):
    def test_budget_is_not_delivery(self):
        self.assertEqual(
            outcomes(dict(finished=False), dict(resolved=True)),
            dict(code=True, delivery=False, success=False),
        )
        self.assertIsNone(outcomes(dict(finished=True), dict(resolved=None))["success"])
        self.assertIsNone(outcomes({}, {})["code"])

    def test_no_oracle(self):
        a = dict(nonempty=True, finished=False, code=False)
        b = dict(nonempty=False, finished=True, code=True)
        self.assertEqual(pick([a, b]), 0)
        self.assertEqual(pick([a, dict(b, nonempty=True)]), 1)
        self.assertEqual(pick([a, dict(a, code=True)]), 0)
        with self.assertRaises(ValueError):
            pick([b])

    def test_pairs(self):
        rows = [
            dict(task="one", seed=i, group=g, code=v)
            for i, g, v in [(1, "S0", True), (1, "M0", False), (2, "S0", False), (2, "M0", True)]
        ]
        stats = paired(rows, "M0", "S0", "code")
        self.assertEqual(
            (stats["wins"], stats["losses"], stats["complete_issues"], stats["issue_average"]),
            (1, 1, 1, 0),
        )
        rows[-1]["code"] = None
        self.assertIsNone(paired(rows, "M0", "S0", "code")["issue_average"])

    def test_failure_cost(self):
        r = dict(tokens=110, seconds=5, success=False, closed=True, delivery=True, code=False)
        stats = summarize([r, dict(r, tokens=50, success=True, code=True)])
        self.assertEqual(stats["tokens_per_success"], 160)
        self.assertIsNone(stats["same_version_pass_per_closed"])

    def test_review(self):
        t = SimpleNamespace(package=["A", "B"], task=dict(trial356=True))
        self.assertTrue(protect(t, 4 * TURN))
        self.assertFalse(protect(t, 4 * TURN + 1))
        t.task.clear()
        self.assertFalse(protect(t, 4 * TURN))
