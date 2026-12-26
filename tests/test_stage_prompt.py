import json
from unittest import TestCase
from test_native_v3562 import timeline
from proworksim_coding import pool, stage_prompt as sp
from proworksim_coding.runtime_contract import bind_surface


class Projection(TestCase):
    def setUp(self):
        t = self.t = timeline()
        t.task.update(
            pool="D", sfd="pool", four_views=True, structured=True, issue="issue", targeted=True
        )
        pool.opening(t)
        team, _ = pool.add(
            t,
            dict(
                assignments=[
                    dict(product="alternative", question=q, input_case="issue")
                    for q in ["boundary", "cause"]
                ]
            ),
        )
        t.graph(pool.compile_plan(t, team), 2)
        t.last_action["A"] = 1
        t.current["A"] = "edited"

    def review(self, status, tree="edited", n=1):
        self.t.emit(
            "artifact_review",
            "B",
            "F2",
            tree=tree,
            status=status,
            audience=["A"],
            result=dict(tree=tree, target="endpoint", invocation="fixed", tests=n, status=status),
        )

    def test_version_and_audience(self):
        t = self.t
        self.review("failed")
        self.assertFalse(sp.receipts(t, "C")["failed_here"])
        self.review("passed", "other")
        self.review("passed", n=0)
        self.assertTrue(sp.receipts(t, "A")["failed_here"])
        self.assertTrue(
            sp.provenance(t, "B", t.package["B"], "base", "edited")["same_version_receipts"]
        )
        self.assertFalse(
            sp.provenance(t, "B", t.package["B"], "base", "guessed")["same_version_receipts"]
        )
        self.review("passed")
        self.assertFalse(sp.receipts(t, "A")["failed_here"])

    def test_layers(self):
        t = self.t
        data = {"assignment": t.plan["work"]["A"]}
        for expected, status in (
            ("challenge", None),
            ("repair", "failed"),
            ("integrate", "passed"),
        ):
            if status:
                self.review(status)
            g = sp.project(t, "A", data, pool.OWNER, False, pool.INDEPENDENT)
            self.assertIn(sp.STAGES[expected], g)
            self.assertEqual(g.count(pool.INDEPENDENT), 1)
            same = dict(assignment=data["assignment"])
            t.task["targeted"] = False
            self.assertEqual(
                sp.project(t, "A", same, pool.OWNER, False, pool.INDEPENDENT), pool.OWNER
            )
            self.assertEqual(same, data)
            t.task["targeted"] = True

    def test_private(self):
        t = self.t
        self.review("invalid_target")
        data = {}
        g = pool.worker_view(t, "C", data, [])
        g = sp.project(t, "C", data, g, True, pool.INDEPENDENT)
        self.assertIn(sp.STAGES["explore"], g)
        self.assertNotIn("endpoint", str(data))
        t.emit("independent_inspection", "C")
        pool.worker_view(t, "C", data, [])
        self.assertNotIn("endpoint", str(data))
        self.assertNotIn("F2", str(data))

    def test_menu(self):
        t = self.t
        menu = pool.registry(t, 5_000_000)
        wire = pool.wire(menu, {})
        self.assertNotIn("$ref", json.dumps(wire))
        self.assertIn("member=B|C", wire["messages"][0]["content"])
        self.assertIn("1..1 distinct", wire["messages"][0]["content"])
        with self.assertRaises(ValueError):
            menu["REVISE_ASSIGNMENT"].schema.model_validate(
                dict(member="A", product="diagnosis", question="boundary", input_case="issue")
            )
        with self.assertRaises(ValueError):
            menu["KEEP"].schema.model_validate(dict(recipient="C"))

    def test_empty_closeout(self):
        data = dict(
            you="A",
            integrator="A",
            owner_progress={"changed": False},
            coordination=dict(phase="collaboration", delivery_phase="last_opportunity"),
        )
        routing = dict(
            context="CURRENT ORGANIZATION\nold\n" + json.dumps(data) + "\nAS:P1 current",
            direct=[],
            reply_ids=[],
            reply_authors={},
            persistent_role=pool.INDEPENDENT,
            team_review=True,
            final_choice=True,
        )
        out = bind_surface(routing, [dict(function=dict(name="finish"))], {})
        self.assertIn("Decline", out)
        self.assertIn("AS:P1", out)
        self.assertEqual(out.count(pool.INDEPENDENT), 1)
