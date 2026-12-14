"""CPU checks for function selection, feedback and the paused-run boundary."""

import sys
import json
from pathlib import Path
from unittest import TestCase
from types import SimpleNamespace
from copy import deepcopy


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import local_tools_v319 as policy
from proworksim import software_public_regressions as regressions


class LocalRepair(TestCase):
    def test_policy(self):
        m = SimpleNamespace(translate=lambda key, wire: deepcopy(wire), WORK=Path("/mock"))
        policy.install(m)
        policy.install(m)
        self.assertEqual(
            (m.WINDOW, m.INPUT, m.OUTPUT, m.SUMMARY_EVENTS), (131072, 98304, 32768, 80)
        )
        self.assertEqual(m.WORK, Path("/mock/v319"))
        card = {"decision_context": {"budget": 1000}}
        wire = dict(
            messages=[
                dict(
                    role="user",
                    content=json.dumps({"public_format_feedback": {"status": "decision_rejected"}}),
                ),
                dict(role="user", content=json.dumps(card)),
            ],
            tools=[dict(function=dict(name=k)) for k in ("run_tests", "staff_wait", "staff_done")],
        )
        result = m.translate("G", wire)
        self.assertEqual(result["tool_choice"], "required")
        self.assertFalse(result["parallel_tool_calls"])
        self.assertEqual(result["tools"], wire["tools"])
        context = json.loads(result["messages"][-1]["content"])["decision_context"]
        self.assertIn("correction", context)
        self.assertEqual(context["budget"], 1000)
        self.assertIn("assertion", context["tool_boundary"])
        self.assertEqual(json.loads(wire["messages"][-1]["content"]), card)

    def test_summary_and_osa(self):
        msgs = [dict(role="user", content="summarize")]
        self.assertEqual(policy.prepare(dict(messages=msgs)), dict(messages=msgs))
        value = policy.prepare(
            dict(messages=msgs, tools=[dict(function=dict(name="activate_organization"))])
        )
        self.assertEqual(value["messages"], msgs)
        self.assertEqual(value["tool_choice"], "required")

    def test_receipts(self):
        for counts, expected in [
            ({"tests_run": 0, "errors": 11, "collected": 10795}, "test_start_error"),
            ({"tests_run": 0, "collected": 0}, "no_cases_collected"),
            ({"tests_run": 0, "collected": 1}, "no_cases_executed"),
            ({"tests_run": None, "errors": None}, "incomplete_case_evidence"),
        ]:
            ev = {"public_execution": {"execution": {"counts": counts}}}
            receipt = dict(
                tree_hash="x",
                selection=None,
                execution_status="FAILED",
                test_sequence=1,
                test_id="report",
            )
            entry = regressions.journal(ev, receipt, {}, nodes={})
            group = regressions.summarize(entry["failed"], include_nodes=True)[0]
            self.assertEqual(group["exception"], expected)
            self.assertNotIn("Rerun this selection", group["detail"])
            self.assertFalse(entry["passed"])
            target = regressions.rerun_targets([group], {}, {"1": receipt})
            self.assertEqual(target["incomplete_selections"][0]["observed"], expected)
            self.assertNotIn("repeat its recorded selection", target["action"])
