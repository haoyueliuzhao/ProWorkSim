import json
from unittest import TestCase
from test_native_v3562 import timeline
from proworksim_coding import pool


class IndependentViews(TestCase):
    def setUp(self):
        t = self.t = timeline()
        t.task.update(
            pool="D",
            sfd="pool",
            four_views=True,
            structured=True,
            issue="issue",
            evidence_arm="pair",
        )
        pool.opening(t)
        work, _ = pool.add(
            t,
            dict(
                assignments=[
                    dict(
                        product=product,
                        question=question,
                        input_case="issue",
                        reason="hidden technical prediction",
                    )
                    for product, question in [
                        ("patch", "cause"),
                        ("diagnosis", "boundary"),
                        ("counterexample", "boundary"),
                    ]
                ]
            ),
        )
        t.graph(pool.compile_plan(t, work), 2)

    def test_private_and_after(self):
        t = self.t
        for m in t.package:
            for step in range(2):
                state = {"team_work": "hidden technical prediction"}
                guide = pool.worker_view(t, m, state, [])
                self.assertEqual(guide.count(pool.INDEPENDENT), 1)
                self.assertNotIn("hidden technical prediction", json.dumps(state))
                if m == "A":
                    continue
                if step == 0:
                    self.assertNotIn("other_active_directions", state)
                    t.emit("independent_inspection", m)
                else:
                    self.assertNotIn(m, state["other_active_directions"])
                    self.assertEqual(len(state["other_active_directions"]), 2)
                    self.assertNotIn(pool.CHALLENGE, guide)

    def test_advisory_coverage(self):
        t = self.t
        self.assertEqual(pool.coverage(t)["shared_angles"], [["C", "D"]])
        self.assertFalse(pool.coverage(t)["consider_falsification"])
        t.registry["latest"]["A"] = "V1"
        t.parked["D"] = dict(until="reassign")
        view = pool.coverage(t)
        self.assertTrue(view["consider_falsification"])
        self.assertEqual(view["assigned_challengers"], [])
        self.assertEqual(view["shared_angles"], [])
        self.assertIn("KEEP", pool.registry(t, 3000000))
        t.current["A"] = t.current["C"] = "edited"
        t.emit("independent_inspection", "C")
        self.assertIn(pool.CHALLENGE, pool.worker_view(t, "C", {}, []))
