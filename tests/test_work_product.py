from unittest import TestCase
import json
from test_native_v3562 import timeline, reply
from proworksim_coding import structured as s, work_product as wp


class Products(TestCase):
    def setUp(self):
        self.t = t = timeline()
        t.task.update(
            structured=True,
            team_review=True,
            incident_response=True,
            product_review=True,
            sfd="D",
            four_views=True,
            issue="public",
        )
        s.base.opening(t)
        t.emit("independent_inspection", "B")

    def test_generated(self):
        t = self.t
        cls = s.contracts(t, {"issue": {"kind": "issue"}}, 3000000)["REVISE"][1]
        raw = dict(
            product="patch",
            focus="Investigate a dependency",
            requirement_refs=["R1"],
            input_refs=["issue"],
        )
        data = wp.derive(cls.model_validate(raw).model_dump())
        self.assertNotIn("dependency", data["objective"])
        self.assertEqual(data["responsibility"], "implement")
        self.assertIn("patch", data["expected_output"])
        with self.assertRaises(ValueError):
            cls.model_validate(dict(raw, expected_output="A report"))
        with self.assertRaises(ValueError):
            cls.model_validate(dict(raw, product="counterexample"))

    def test_repeat(self):
        t = self.t
        for _ in range(2):
            t.emit("execution_incident", "A", status="dependency", module="fixture")
        a = dict(
            product="diagnosis",
            focus="Is fixture missing?",
            requirement_refs=["R1"],
            input_refs=["issue"],
        )

        def choose(m, w):
            st = json.loads(w["messages"][1]["content"])
            if st.get("correction"):
                self.assertIn("KEEP", st["available_actions"])
                return reply("KEEP")
            return reply("REVISE", **a)

        choose.remaining = 3000000
        self.assertEqual(s.decide(t, choose), "REVISE")
        a["focus"] = "Check the fixture error again"
        with self.assertRaises(wp.RepeatedWork):
            wp.guard(t, a)
        wp.guard(t, dict(a, product="alternative"))
        wp.guard(t, dict(a, focus="Trace a different source"))
        t.emit("execution_incident", "A", status="sdk_stuck")
        self.assertEqual(s.decide(t, choose), "KEEP")
        t.current["A"] = "new"
        t.emit("produced", "A")
        wp.guard(t, a)

    def test_keep_report(self):
        t = self.t
        item = dict(
            tree="version",
            recipient="A",
            digest="d",
            patch="raw",
            message="New observations",
            details={"evidence": "fresh"},
        )
        self.assertIs(wp.separate(t, item, "F1"), item)
        t.current["A"] = "version"
        seen = wp.separate(t, item, "F1")
        self.assertEqual(seen["details"]["evidence"], "fresh")
        self.assertEqual(seen["message"], item["message"])
        self.assertFalse({"digest", "patch"} & seen.keys())
        self.assertEqual(wp.view(t)["reused_attachments"], 1)
        t.current["A"] = "other"
        t.messages["F1"] = dict(author="B", recipient="A", patch=True, tree="version", seen=None)
        self.assertIs(wp.separate(t, item, "F2"), item)
        t.messages["F1"]["seen"] = 7
        self.assertNotIn("digest", wp.separate(t, item, "F3"))
