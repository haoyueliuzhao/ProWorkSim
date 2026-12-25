import json
from unittest import TestCase
from test_native_v3562 import timeline, reply
from proworksim_coding import incident_response as ir, structured as s, team_review


class Recovery(TestCase):
    def setUp(self):
        t = self.t = timeline()
        t.task.update(
            structured=True,
            team_review=True,
            incident_response=True,
            sfd="D",
            four_views=True,
            issue="public",
        )
        s.base.opening(t)
        t.emit("independent_inspection", "B")

    def dependency(self, m, code=1):
        t = self.t
        t.last_action[m] = t.emit("action", m, tokens=25, tools=["terminal"])
        ir.record(
            t,
            m,
            dict(
                status="paused",
                before="base",
                initial_observation=[
                    dict(
                        tool="terminal",
                        exit_code=code,
                        output="Traceback (most recent call last)\nModuleNotFoundError: No module named 'missing_dep'\nprivate text",
                    )
                ],
            ),
        )

    def test_dependency_at_team_level(self):
        t = self.t
        self.dependency("A", 0)
        self.dependency("A")
        self.assertFalse(s.signals(t))
        self.dependency("B")

        def keep(m, w):
            self.assertNotIn("private text", str(w))
            group = json.loads(w["messages"][1]["content"])["observed_dependency_failures"][0]
            self.assertEqual(group["members"], ["A", "B"])
            self.assertEqual(group["count"], 2)
            return reply("KEEP")

        keep.remaining = 3000000
        self.assertEqual(s.decide(t, keep), "KEEP")
        self.dependency("A")
        self.assertFalse(s.signals(t))
        self.dependency("B")
        self.assertIn("dependency_block", [x["kind"] for x in s.signals(t).values()])

    def test_recovery_bound(self):
        t = self.t
        t.last_action["A"] = t.emit("action", "A", tools=[], tokens=50, status="stuck")
        n = {}
        self.assertFalse(ir.resume_owner(t, dict(status="stuck"), ir.TURN, n))
        self.assertFalse(ir.resume_owner(t, dict(status="stuck", final_choice=True), 2500000, n))
        self.assertEqual(
            [ir.resume_owner(t, dict(status="stuck"), 3000000, n) for _ in range(3)],
            [True, True, False],
        )
        self.assertIn("A", n)

    def test_no_auto_choice_when_repeated_invalid(self):
        t = self.t
        team_review.park(t, "END")
        t.emit("execution_incident", "A", status="sdk_stuck")
        calls = []

        def invalid(m, w):
            calls.append(w)
            return dict(choices=[dict(message={})])

        invalid.remaining = 3000000
        self.assertIsNone(s.decide(t, invalid))
        self.assertEqual(len(calls), 2)
        self.assertTrue(team_review.idle(t))
        self.assertEqual(t.events[-1]["status"], "rejected")
        self.assertFalse(s.signals(t))

    def test_stuck_wakes_parked_partner(self):
        t = self.t
        team_review.park(t, "END")
        t.emit("execution_incident", "A", status="sdk_stuck")

        def transfer(m, w):
            return reply(
                "REVISE",
                objective="Independent patch",
                expected_output="patch",
                responsibility="implement",
                requirement_refs=["R1"],
                input_refs=["issue"],
                deliver_to="A",
                verification="investigate",
            )

        transfer.remaining = 2500000
        self.assertEqual(s.decide(t, transfer), "REVISE")
        self.assertFalse(team_review.idle(t))
        self.assertEqual(t.queue, ["B", "A"])
        self.assertEqual(t.plan["integrator"], "A")
        self.assertEqual(t.plan["work"]["B"]["responsibility"], "implement")
