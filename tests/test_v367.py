import json
from unittest import TestCase
from test_native_v3562 import timeline
from proworksim_coding import pool, stage_prompt, incident_response
from proworksim_coding.runtime_contract import bind_surface, check_surface


class Handoff(TestCase):
    def setUp(self):
        t = self.t = timeline()
        t.task.update(
            pool="D", targeted=True, sfd="pool", four_views=True, structured=True, issue="issue"
        )
        pool.opening(t)
        self.job = dict(job="cause", input_case="issue")
        team, _ = pool.add(t, dict(assignments=[self.job]))
        t.graph(pool.compile_plan(t, team), 2)
        self.first = t.package["B"]

    def step(self, tokens):
        t = self.t
        t.last_action["A"] = t.emit("action", "A", tokens=tokens, tools=["think"])
        sigs = pool.triggers(t, 3_000_000)
        t.emit("decision_window", "controller", keys=list(sigs))
        return [x["level"] for x in sigs.values() if x["kind"] == "no_new_product"]

    def test_stall(self):
        self.assertEqual(self.step(350000), [1])
        self.assertEqual(self.step(10000), [])
        self.assertEqual(self.step(340000), [2])
        self.t.emit("produced", "A")
        self.assertEqual(self.step(120000), [])
        self.assertEqual(self.step(230000), [1])

    def test_paused_or_sealed(self):
        t = self.t
        t.parked["B"] = dict(until="candidate")
        work, _ = pool.resume(t, dict(member="B"))
        t.graph(pool.compile_plan(t, work), 3)
        self.assertEqual(t.package["B"], self.first)
        pool.park(t, "B", "stuck")
        work, _ = pool.resume(t, dict(member="B"))
        self.assertEqual(work["B"]["continuation_of"], self.first)
        t.graph(pool.compile_plan(t, work), 4)
        self.assertNotEqual(t.package["B"], self.first)
        t.parked.clear()
        with self.assertRaises(ValueError):
            pool.revise(t, dict(member="B", **self.job))

    def test_transfer(self):
        t = self.t
        pool.park(t, "B", "unreturned")
        work, _ = pool.add(t, dict(assignments=[self.job]))
        self.assertEqual(work["C"]["continuation_of"], self.first)
        t.graph(pool.compile_plan(t, work), 3)
        self.assertNotIn("RESUME", pool.registry(t, 4_000_000))

    def test_job_menu(self):
        t = self.t

        def validate(job):
            obj = pool.registry(t, 5_000_000)["REVISE_ASSIGNMENT"].schema
            return obj.model_validate(dict(member="B", input_case="issue", job=job)).model_dump()

        with self.assertRaises(ValueError):
            validate("verification")
        t.current["A"] = "v"
        self.assertEqual(pool.make_spec(t, validate("verification"))["product"], "counterexample")
        self.assertEqual(pool.make_spec(t, validate("patch"))["product"], "patch")

    def test_localized_vs_status(self):
        t = self.t
        self.step(1000)
        t.messages["F1"] = dict(recipient="A", seen=7, claim="investigating", patch=False)

        def phase():
            s = dict(assignment=t.plan["work"]["A"], owner_progress=dict(steps=8, tokens=200000))
            stage_prompt.project(t, "A", s, pool.OWNER, False, pool.INDEPENDENT)
            return s["work_phase"]

        self.assertEqual(phase(), "distinguish")
        t.messages["F1"]["claim"] = "A caller in src/widget.py ignores the result"
        self.assertEqual(phase(), "implement")

    def test_decline(self):
        for changed in (True, False):
            s = dict(
                you="A",
                integrator="A",
                coordination=dict(phase="solo", delivery_phase="last_opportunity"),
                owner_progress={"changed": changed},
            )
            rt = dict(
                context="CURRENT ORGANIZATION\nbase\n" + json.dumps(s) + "\nold",
                persistent_role=pool.INDEPENDENT,
                final_choice=True,
                explicit_decline=True,
                team_review=True,
                direct=[],
                reply_authors={},
                reply_ids=[],
            )
            tools = [
                dict(
                    function=dict(
                        name="finish",
                        parameters=dict(
                            properties=dict(message={}, summary={}), required=["message"]
                        ),
                    )
                )
            ]
            content = bind_surface(rt, tools, {})
            check_surface(dict(tools=tools, messages=[dict(content=content)]))
            self.assertEqual(
                [x["function"]["name"] for x in tools],
                ["finish", "decline"] if changed else ["decline"],
            )

    def test_setup_not_permanent(self):
        failed = dict(event_type="execution_incident", status="dependency")
        self.assertIn("mode=find", incident_response.recovery([failed]))
        self.assertIsNone(
            incident_response.recovery(
                [failed, dict(event_type="check_result", status="passed", tests=2)]
            )
        )
