"""Mechanism controls, no model or network access."""

import copy
import unittest
from proworksim import software_team_v322 as t


class Controls(unittest.TestCase):
    def setUp(self):
        self.before = dict(
            possible_gaps=["unresolved peer evidence"],
            workload=dict(
                version=10,
                owners={"A": ["job"], "B": []},
                receipts=["E1"],
                findings=[28],
                pending=[],
                blocked={},
            ),
        )
        self.after = copy.deepcopy(self.before)
        self.after["workload"].update(version=12, owners={"B": ["job"], "A": []})
        self.after["previous_assessment"] = dict(status="CHANGE", version=12)

    def stale(self, **kw):
        return t.stale_trigger(
            self.before,
            self.after,
            **dict(dict(action="read_file", observation=None, event=None), **kw),
        )

    def test_feedback(self):
        self.assertTrue(self.stale())
        for event in [
            dict(event={"conflict": True}),
            dict(observation={"id": "O2"}),
            dict(error="dynamic_owner_required"),
            dict(risk=True),
            dict(action="fix_patch"),
        ]:
            self.assertFalse(self.stale(**event))
        self.after["workload"]["receipts"].append("E2")
        self.assertFalse(self.stale())

    def test_unavailable(self):
        self.after["workload"]["owners"].pop("B")
        self.assertFalse(self.stale())

    def test_new_demand(self):
        self.after["workload"]["pending"].append("channel")
        self.assertFalse(self.stale())

    def test_counts(self):
        self.assertEqual(t.compare_counts("Ran 12778 tests in 359.061s\nFAILED"), 12778)
        self.assertIsNone(t.compare_counts("Ran 2 tests in .2s\nRan 1 test in .1s"))
        self.assertEqual(
            t.classify({"executed": True, "passed": False, "counts": {"tests_run": None}}),
            "unparsed",
        )
        self.assertEqual(
            t.classify({"executed": True, "passed": True, "counts": {"tests_run": 0}}), "zero_cases"
        )
        self.assertEqual(
            t.classify(
                {"executed": True, "passed": False, "counts": {"tests_run": 0, "errors": 1}}
            ),
            "collection_or_setup_error",
        )
        self.assertEqual(t.classify({"executed": False}), "not_executed")

    def test_public_frontend(self):
        from types import SimpleNamespace

        w = SimpleNamespace(
            public_test_entry={
                "cwd": "/testbed",
                "hidden_material_used": False,
                "timeout_seconds": 300,
                "argv": ["python", "tests/runtests.py", "--noinput", "--parallel", "1"],
            },
            _bundle=lambda actor: (
                None,
                None,
                dict(
                    files={"tests/alpha/test_beta.py": "def test_one(): pass"},
                    entry_metadata={
                        "tests/alpha/test_beta.py": {"kind": "file", "encoding": "utf-8"}
                    },
                ),
            ),
        )
        self.assertEqual(
            t.test_hint(w, "A")["format_example_only"]["selection"]["targets"], ["alpha.test_beta"]
        )

    def test_separate_conditions(self):
        tools = [
            dict(name="fix_patch", description="old", parameters=dict(properties={"task_ids": {}}))
        ]
        self.assertIn("unbound", t.published_tools(tools, True)[0]["description"])
        self.assertEqual(tools, t.published_tools(tools, False))
