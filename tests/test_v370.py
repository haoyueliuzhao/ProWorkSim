"""Role-specific cues, observed overlap and one ordinary return opportunity."""

from unittest import TestCase
from test_native_v3562 import timeline
from proworksim_coding import closure, pool


class Contribution(TestCase):
    def setUp(self):
        t = self.t = timeline()
        t.task.update(
            pool="D", sfd="pool", four_views=True, structured=True, issue="issue", graph_focus=True
        )
        pool.opening(t)
        team, _ = pool.add(
            t,
            dict(
                assignments=[
                    dict(job="patch", input_case="issue"),
                    dict(job="cause", input_case="issue"),
                ]
            ),
        )
        t.graph(pool.compile_plan(t, team), 2)

    def step(self, m="B", tokens=5000):
        t = self.t
        t.last_action[m] = t.emit("action", m, tools=["terminal"], tokens=tokens)

    def check(self, m="B", target="case", status="passed"):
        return self.t.emit(
            "check_result", m, invocation="run", status=status, test_target=target, tests=2
        )

    def goal(self, m="B", due=True):
        t = self.t
        s = dict(
            assignment=t.plan["work"][m],
            assignment_id="AS:" + t.package[m],
            report_due=due,
            coordination={},
            work_progress=closure.activity(t, m),
            other_active_directions=pool.directions(t, m),
        )
        route = dict(
            audit_phase="challenge",
            direct=["A"],
            reply_authors={},
            received_patches={},
            permitted=[],
        )
        guide = closure.compile_view(t, m, s, route, [])
        self.assertEqual(guide.count("Current objective:"), 1)
        return s

    def test_one_return_after_receipt(self):
        t = self.t
        self.step()
        self.check()
        before = self.goal()
        self.assertEqual(before["primary_goal"], "explore")
        self.assertNotIn("work_progress", before)
        self.assertNotIn("other_active_directions", before)
        t.emit("independent_inspection", "B")
        s = self.goal()
        self.assertEqual(s["primary_goal"], "return")
        self.assertNotIn("objective", s["other_active_directions"]["C"])
        self.assertFalse(s["work_progress"]["turn_after_check"])
        self.step()
        self.assertEqual(self.goal()["primary_goal"], "implement")
        self.assertTrue(closure.activity(t, "B")["turn_after_check"])

    def test_delivered_or_no_report_request(self):
        t = self.t
        t.emit("independent_inspection", "B")
        self.step(tokens=closure.REPORT_BUDGET)
        self.assertEqual(self.goal(due=False)["primary_goal"], "implement")
        self.assertEqual(self.goal()["primary_goal"], "return")
        t.emit("send", "B", "A", mode="explicit")
        self.assertNotIn("return_now", closure.activity(t, "B"))

    def test_import_not_own_implementation(self):
        t = self.t
        t.emit("independent_inspection", "B")
        t.current["B"] = "peer"
        t.emit("artifact_checkpoint", "B", status="created", paths=["src/x.py"])
        t.emit("artifact_checkpoint", "B", status="applied")
        self.assertEqual(self.goal()["primary_goal"], "implement")
        t.current["B"] = "probe"
        t.emit(
            "artifact_checkpoint",
            "B",
            status="created",
            paths=["tests/test_x.py", "src/x.py.backup"],
        )
        self.assertEqual(self.goal()["primary_goal"], "implement")
        t.current["B"] = "edit"
        t.emit("artifact_checkpoint", "B", status="created", paths=["src/x.py"])
        self.assertEqual(self.goal()["primary_goal"], "challenge")
        t.current["B"] = "base"
        t.emit("artifact_checkpoint", "B", status="reverted")
        self.assertEqual(self.goal()["primary_goal"], "implement")

    def test_patch_job_reviews_own_version(self):
        t = self.t
        t.emit("independent_inspection", "B")
        t.current["B"] = "draft"
        t.emit("artifact_checkpoint", "B", status="created", paths=["src/x.py"])
        t.messages["F1"] = dict(author="A", recipient="B", tree="owner", patch=True)
        t.emit("pool_input", "B", "F1")
        state = dict(
            assignment=t.plan["work"]["B"],
            assignment_id="AS:" + t.package["B"],
            coordination={},
            candidate_review=dict(tree="owner", finding="F1"),
            work_progress=closure.activity(t, "B"),
        )
        guide = closure.compile_view(
            t, "B", state, dict(direct=["A"], reply_authors={}, audit_phase="challenge"), []
        )
        self.assertEqual(state["evidence_board"]["checked_snapshot"], "draft")
        self.assertIn("current local implementation", guide)

    def test_overlap_requires_matching_output_and_input(self):
        self.check("A")
        self.check("B", "other")
        self.check("C", status="failed")
        self.t.current["B"] = "new"
        self.check("B")
        self.assertFalse(pool.coverage(self.t)["repeated_checks"])
        self.t.current["B"] = "base"
        self.check("B")
        (row,) = pool.coverage(self.t)["repeated_checks"]
        self.assertEqual((row["by"], row["also_checked_by"]), ("B", "A"))

    def test_dedup_and_no_new_trigger_for_unchanged_observation(self):
        t = self.t
        self.step()
        self.check()
        self.step(tokens=closure.REPORT_BUDGET)
        self.check()
        x = closure.activity(t, "B")
        self.assertEqual(x["distinct_checks"], 1)
        self.assertTrue(x["review_repetition"])
        sig = pool.triggers(t, 3000000)
        self.assertEqual(sum(e["kind"] == "repeated_input" for e in sig.values()), 1)
        t.emit("decision_window", "controller", keys=list(sig))
        self.step()
        self.check()
        self.assertFalse(pool.triggers(t, 3000000))
        self.check(target="different")
        self.assertNotIn("review_repetition", closure.activity(t, "B"))

    def test_review_gap_only_after_normal_turn_and_once_per_assignment(self):
        t = self.t
        t.emit("independent_inspection", "B")

        def alerts():
            pending = pool.triggers(t, 3_000_000)
            t.emit("decision_window", "controller", keys=list(pending))
            return [x for x in pending.values() if x["kind"] == "review_gap"]

        self.step(tokens=closure.REPORT_BUDGET)
        self.assertFalse(alerts())
        self.step()
        self.assertEqual(len(alerts()), 1)
        self.step()
        self.assertFalse(alerts())
        self.check()
        self.assertNotIn("review_gap", closure.activity(t, "B"))

    def test_owner_does_not_lose_failure(self):
        t = self.t
        t.current["A"] = "edit"
        n = self.check("A", status="failed")
        self.step("A", closure.REPORT_BUDGET)
        s = self.goal("A", False)
        self.assertEqual(s["primary_goal"], "repair")
        self.assertTrue(s["evidence_board"]["reassess_expectation"])
        self.assertEqual(s["evidence_board"]["priority_evidence"], n)
