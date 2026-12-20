from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from proworksim_coding.adaptive import compile_answer, independent, observe, assignment
from proworksim_coding.graph_window import initialize
from proworksim_coding.temporal import Timeline
from proworksim_coding.model import Local


def reply(name, **kw):
    return dict(
        choices=[
            dict(
                finish_reason="tool_calls",
                message=dict(tool_calls=[dict(function=dict(name=name, arguments=json.dumps(kw)))]),
            )
        ]
    )


class NewGraph(unittest.TestCase):
    def setUp(self):
        self.t = Timeline(
            dict(
                verification=True,
                unified=True,
                flow=True,
                adaptive=True,
                base_tree="base",
                requirements={"R1": "one", "R2": "two"},
            )
        )
        initialize(self.t, None, "K")

    def test_empty_keep_distinct_from_d7(self):
        self.assertFalse(compile_answer(reply("KEEP"), self.t, [])["dims"])
        self.assertEqual(
            compile_answer(reply("KEEP", next="B", focus_events=[9]), self.t, [9])["dims"], ["D7"]
        )
        with self.assertRaises(ValueError):
            compile_answer(reply("KEEP", next="C"), self.t, [])
        with self.assertRaises(ValueError):
            compile_answer(reply("CHANGE", team=[{"member": "A"}]), self.t, [])

    def test_disjoint_output_with_atomic_update(self):
        orig = deepcopy(self.t.plan)
        d = compile_answer(
            reply("CHANGE", team=[dict(member="B", angle="boundary", check="entry")], next="B"),
            self.t,
            [],
        )
        self.assertEqual(d["dims"], ["D1", "D5", "D7"])
        self.assertEqual(orig, self.t.plan)
        self.t.graph(d["plan"], 2)
        self.assertIn("boundary", assignment(self.t, "B")["question"])
        self.assertEqual(assignment(self.t, "B")["use_for"], self.t.package["A"])
        with self.assertRaises(ValueError):
            compile_answer(
                reply("CHANGE", team=[dict(member="B", angle="behavior", scope=["R1", "R2"])]),
                self.t,
                [],
            )
        with self.assertRaises(ValueError):
            compile_answer(
                reply(
                    "CHANGE",
                    team=[dict(member="A", needs=[dict(producer="B", kind="patch", wait="hard")])],
                ),
                self.t,
                [],
            )

    def test_evidence_window_is_bounded(self):
        self.assertTrue(independent(self.t, "A"))
        self.t.cost["A"] = [1, 1, 1]
        self.assertFalse(independent(self.t, "A"))
        before = observe(self.t, 4000000)[1:]
        self.t.graph(self.t.plan, 2)
        self.assertEqual(before, observe(self.t, 4000000)[1:])
        self.t.cost["B"] = [1] * 6
        after = observe(self.t, 4000000)
        self.assertNotEqual(before, after[1:])
        self.assertIn("output/B", after[0])

    def test_no_d6_loss(self):
        self.t.current["A"] = "changed"
        self.t.registry["current_files"]["A"] = {"src.py": "before"}
        with self.assertRaises(ValueError):
            compile_answer(
                reply(
                    "CHANGE",
                    integrator="B",
                    team=[dict(member="A", deliver_to="B"), dict(member="B", deliver_to="none")],
                ),
                self.t,
                [],
            )

    def test_context_reduction_preserves_tools_and_issue(self):
        with TemporaryDirectory() as tmp:
            m = Local(None, Path(tmp))
            m.fit_history = True

            def post(endpoint, q):
                if endpoint == "/tokenize":
                    return dict(count=len(q["messages"][1]["content"]))
                self.assertEqual(q["messages"][0]["content"], "issue")
                self.assertEqual(q["messages"][1]["tool_call_id"], "a")
                self.assertLess(len(q["messages"][1]["content"]), 98304)
                return dict(model=m.model, usage=dict(total_tokens=5274))

            m.post = post
            wire = dict(
                messages=[
                    dict(content="issue", role="user"),
                    dict(role="tool", tool_call_id="a", content="v" * 99000),
                ]
            )
            m("A", wire)
            self.assertEqual(len(wire["messages"][1]["content"]), 99000)
            self.assertEqual(m.used, 5274)
