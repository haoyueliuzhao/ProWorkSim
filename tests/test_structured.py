"""Exercise the same schema and controller used by the live structured arm."""

import json
from unittest import TestCase
from unittest.mock import patch
from test_native_v3562 import timeline, reply
from proworksim_coding import structured as s
from proworksim_coding.linked_views import build


class Structured(TestCase):
    def setUp(self):
        self.t = t = timeline()
        t.task.update(
            issue="original",
            panel3562="A1",
            sfd="D",
            four_views=True,
            structured=True,
            owner_feedback=True,
            work_gap=True,
        )
        s.base.opening(t)
        t.emit("independent_inspection", "B")
        self.args = dict(
            requirement_refs=["R1"],
            objective="What does the public entry point return?",
            expected_output="Examples and limits",
            input_refs=["issue"],
            deliver_to="A",
            verification="investigate",
        )

    def ask(self, op, **kw):
        t = self.t
        t.emit(
            "adjustment_request",
            "A",
            "B",
            basis=1,
            problem="missing information",
            request=str(len(t.events)),
        )

        class Model:
            remaining = 3000000

            def __call__(self, m, wire):
                state = json.loads(wire["messages"][1]["content"])
                self.state = state
                assert state["available_actions"] == [
                    tool["function"]["name"] for tool in wire["tools"]
                ]
                assert "official_result" not in json.dumps(state)
                return dict(reply(op, **kw), id="mock")

        return s.decide(t, Model())

    def test_keep_and_rejection(self):
        self.assertEqual(self.ask("KEEP", reason="unchanged"), "KEEP")
        self.assertIsNone(self.ask("KEEP", objective="not allowed"))
        self.assertIsNone(self.ask("END", assignment_id="AS:P8"))
        self.assertEqual(self.t.graph_version, 1)
        self.assertEqual(self.ask("END", assignment_id="AS:P2"), "END")
        self.assertEqual(self.t.package, {"A": "P1"})

    def test_wait_expiry(self):
        self.assertEqual(self.ask("WAIT", wait_for="next_report", owner_turns=2), "WAIT")
        self.t.cost["A"].append(4)
        self.assertFalse(s.resume_wait(self.t))
        self.t.cost["A"].append(4)
        self.assertTrue(s.resume_wait(self.t))
        self.assertFalse(s.base.waiting(self.t))
        self.assertNotIn("WAIT", s.contracts(self.t, s.base.materials(self.t), 4000000))
        self.assertIn("wait_expired", [o["kind"] for o in s.signals(self.t).values()])

    def test_wait_resume(self):
        self.assertEqual(self.ask("WAIT", wait_for="next_report", owner_turns=3), "WAIT")
        self.t.send(
            dict(
                author="A",
                recipient="B",
                id="F1",
                tree="base",
                sent_at=0,
                message="new",
            )
        )
        self.assertTrue(s.resume_wait(self.t))
        self.assertIn("F1", self.t.plan["work"]["B"]["inputs"])

    def test_scope_and_rollback(self):
        self.assertIsNone(self.ask("REVISE", **dict(self.args, verification="candidate")))
        self.assertIsNone(self.ask("ROUTE", input_refs=["F1"], recipient="B"))
        with patch.object(s, "worker_state", side_effect=ValueError("projection failed")):
            self.assertIsNone(self.ask("REVISE", **self.args))
        self.assertEqual(self.t.events[-1]["status"], "apply_failed")
        self.assertEqual(self.t.graph_version, 1)
        self.assertEqual(self.ask("REVISE", max_tokens=300000, **self.args), "REVISE")
        self.assertEqual(self.t.plan["work"]["B"]["max_tokens"], 300000)
        self.assertIsNone(self.ask("REVISE", **self.args))

    def test_no_progress_once(self):
        t = self.t
        for i in range(s.STALL_TURNS):
            t.last_action["A"] = t.emit("action", "A", tokens=41000, tools=["think"])
        self.assertEqual([x["kind"] for x in s.signals(t).values()], ["progress_review"])
        self.ask("KEEP")
        self.assertEqual(s.signals(t), {})

    def test_repetition(self):
        t = self.t
        for i in range(3):
            t.emit(
                "check_result",
                "A",
                status="passed",
                tests=5,
                test_target="test",
                invocation="i",
                method="run",
            )
        t.emit(
            "check_result",
            "B",
            status="passed",
            tests=5,
            test_target="test",
            invocation="i",
            method="run",
        )
        t.emit(
            "check_result",
            "A",
            status="failed",
            tests=5,
            test_target="test",
            invocation="i",
            method="run",
        )
        t.emit(
            "check_result",
            "A",
            status="passed",
            tests=0,
            test_target="test",
            invocation="i",
            method="run",
        )
        graph = build(t.task, t.events, t.registry)
        self.assertEqual(len(graph["evidence"]["duplicate_runs"]), 2)
        self.assertEqual(
            sum(e["type"] == "TestEvidence" for e in graph["evidence"]["nodes"].values()),
            3,
        )
        self.assertEqual(graph["task"]["nodes"]["R1"]["status"], "OPEN")
        self.assertTrue(
            all(e["independence"] == "UNKNOWN" for e in graph["evidence"]["nodes"].values())
        )
        self.assertTrue(any(e["type"] == "SUPERSEDES" for e in graph["evidence"]["edges"]))

    def test_prior_result_not_new_version(self):
        t = self.t
        t.emit(
            "check_result",
            "A",
            status="passed",
            tests=1,
            test_target="test",
            invocation="i",
            method="run",
        )
        t.emit("action", "A", tree="new", tools=["file_editor"])
        graph = build(t.task, t.events, t.registry)
        self.assertIn("STALE", [e["status"] for e in graph["evidence"]["nodes"].values()])
        self.assertFalse(
            any("official_result" in row for row in graph["artifact"]["nodes"].values())
        )
