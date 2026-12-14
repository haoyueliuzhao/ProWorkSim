"""The decoder may constrain empty submission, but may not change the decision."""

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import local_tools_v320 as policy


def tool(name):
    return dict(
        type="function",
        function=dict(
            name=name,
            parameters=dict(type="object", properties={}, required=[], additionalProperties=False),
        ),
    )


class SubmitTest(TestCase):
    def test_restrict_only_submission(self):
        q = dict(tool_choice="required", tools=[tool("staff_done"), tool("submit_integration")])
        expected = deepcopy(q)
        result = policy.prepare(q)
        self.assertEqual(q, expected)
        self.assertEqual(result["tool_choice"], q["tool_choice"])
        self.assertTrue(result["tools"][1]["function"].pop("strict"))
        self.assertEqual(result, q)

    def test_no_new_authority(self):
        q = dict(tools=[tool("list_files")])
        self.assertEqual(policy.prepare(q), q)
        self.assertEqual(policy.prepare({}), {})

    def test_refuse_changed_schema(self):
        t = tool("submit_integration")
        t["function"]["parameters"]["properties"]["task_ids"] = {"type": "array"}
        with self.assertRaises(ValueError):
            policy.prepare(dict(tools=[t]))

    def test_truncation_cannot_submit(self):
        call = dict(function=dict(name="submit_integration", arguments="{}"))
        choice = dict(message=dict(tool_calls=[call]), finish_reason="length")
        with self.assertRaises(ValueError):
            policy.require_complete_submission(choice)
        choice["finish_reason"] = "tool_calls"
        policy.require_complete_submission(choice)
        call["function"]["arguments"] = '{"message":"not an authorization"}'
        policy.require_complete_submission(choice)
        self.assertIn("message", call["function"]["arguments"])

    def test_replicas(self):
        for i in (0, 1):
            local = SimpleNamespace(
                WEIGHTS=Path("/weights"), WORK=Path("/weights"), translate=lambda k, w: w
            )
            policy.install(local, i)
            self.assertEqual(local.REPLICA, i)
            self.assertEqual(local.WORK, Path("/weights/v320"))
            self.assertEqual(local.WINDOW, 131072)
            self.assertEqual(local.INPUT, 98304)
        with self.assertRaises(ValueError):
            policy.install(None, 2)
