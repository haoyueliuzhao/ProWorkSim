import json
import tempfile
from pathlib import Path
from unittest import TestCase
from test_native_v3562 import timeline, reply
from proworksim_coding import structured as s, team_review, reliability
from proworksim_coding.public_checks import install_probe


class TeamReview(TestCase):
    def setUp(self):
        self.t = t = timeline()
        t.task.update(structured=True, team_review=True, sfd="D", four_views=True, issue="public")
        s.base.opening(t)
        t.emit("independent_inspection", "B")

    def test_recall_during_unchanged_checkout(self):
        t = self.t
        team_review.park(t, "finished")

        def decide(m, wire):
            state = json.loads(wire["messages"][1]["content"])
            self.assertTrue(state["current_organization"]["partner_on_standby"])
            self.assertEqual(set(state["available_actions"]), {"KEEP", "REVISE"})
            self.assertTrue(any(x["kind"] == "owner_progress" for x in state["trigger"]))
            return reply(
                "REVISE",
                objective="Check an alternative",
                expected_output="Patch or limits",
                requirement_refs=["R1"],
                input_refs=["issue"],
                deliver_to="A",
                verification="investigate",
            )

        decide.remaining = 3000000
        for _ in range(8):
            t.last_action["A"] = t.emit("action", "A", tokens=35000, tools=["terminal"])
        self.assertEqual(s.decide(t, decide), "REVISE")
        self.assertFalse(team_review.idle(t))
        self.assertNotIn("owner_progress", [v["kind"] for v in s.signals(t).values()])

    def test_owner_budget_protected(self):
        t = self.t
        team_review.park(t, "END")
        for _ in range(8):
            t.last_action["A"] = t.emit("action", "A", tokens=35000, tools=["terminal"])

        def no_call(*args):
            self.fail("spent owner reserve")

        no_call.remaining = 250000
        self.assertIsNone(s.decide(t, no_call))
        self.assertTrue(team_review.idle(t))

    def test_empty(self):
        r = dict(termination="finished", finished=True, explicit_finish=True)
        self.assertEqual(reliability.final_state(dict(r, empty_candidate=True)), "EMPTY_SUBMISSION")
        self.assertEqual(reliability.final_state(dict(r, empty_candidate=False)), "DELIVERED")

    def test_probe_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "root"
            root.mkdir()
            (root / "tests").symlink_to(Path(d))
            with self.assertRaises(ValueError):
                install_probe(root, dict(target="tests/test_a.py", body=b"new"))
            (root / "test_existing.py").write_bytes(b"original")
            with self.assertRaises(ValueError):
                install_probe(root, dict(target="test_existing.py", body=b"new"))
            self.assertEqual((root / "test_existing.py").read_bytes(), b"original")
