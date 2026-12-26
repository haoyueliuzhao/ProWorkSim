"""Version, audience and handoff regression checks for the active organization controller."""

from unittest import TestCase
from test_native_v3562 import timeline
from proworksim_coding import closure, pool, stage_prompt, evidence


class Handoff(TestCase):
    def setUp(self):
        t = self.t = timeline()
        t.task.update(pool="D", sfd="pool", four_views=True, structured=True, issue="issue")
        pool.opening(t)
        work, _ = pool.add(t, dict(assignments=[dict(job="cause", input_case="issue")]))
        t.graph(pool.compile_plan(t, work), 2)
        t.emit("independent_inspection", "B")
        self.key = t.package["B"]

    def test_due_is_scoped_and_clears(self):
        t = self.t
        t.emit("action", "B", tokens=170000)
        pool.after_batch(t, {}, set(), {})
        self.assertTrue(pool.report_due(t, "B"))
        t.messages["F1"] = dict(author="B", package=self.key, recipient="A", report=False)
        self.assertTrue(pool.report_due(t, "B"))
        t.messages["F1"]["report"] = True
        pool.after_batch(t, {}, set(), {})
        self.assertFalse(pool.report_due(t, "B"))
        self.assertEqual(sum(e["event_type"] == "report_requested" for e in t.events), 1)
        work, _ = pool.revise(t, dict(member="B", job="entrypoint", input_case="issue"))
        t.graph(pool.compile_plan(t, work), 3)
        self.assertFalse(pool.report_due(t, "B"))
        t.emit("action", "B", tokens=170000)
        pool.after_batch(t, {}, set(), {})
        self.assertTrue(pool.report_due(t, "B"))

    def review(self):
        return self.t.emit(
            "artifact_review",
            "B",
            "F2",
            tree="candidate",
            audience=["A"],
            status="failed",
            requirement_scope=["R1"],
            result=dict(
                tree="candidate",
                target="existing_case",
                invocation="i",
                status="failed",
                tests=2,
                reference=dict(tree="base", invocation="i", status="passed", tests=2),
            ),
        )

    def test_automatic_binding_does_not_certify_claim(self):
        t = self.t
        n = self.review()
        t.emit("check_result", "B", tree="private", tests=0, status="failed", invocation="empty")
        for claim in (None, "made_up"):
            link = stage_prompt.provenance(t, "B", self.key, "working", claim)
            self.assertFalse(link["same_version_receipts"])
            self.assertIsNone(link["claimed_snapshot"])
            (r,) = link["observed_checks"]
            self.assertEqual(
                (r["event"], r["tree"], r["input_id"], r["finding"], r["scope"], r["signal"]),
                (n, "candidate", "i", "F2", ["R1"], "passed_to_failed"),
            )
        for author, key in [("A", self.key), ("B", "another")]:
            self.assertFalse(
                stage_prompt.provenance(t, author, key, "working", None)["observed_checks"]
            )

    def test_reassign_before_any_report(self):
        t = self.t
        t.emit("execution_incident", "B", status="dependency", private_text="secret")
        n = self.review()
        pool.result_record(t, "B", "reassigned")
        work, _ = pool.revise(t, dict(member="B", job="entrypoint", input_case="issue"))
        t.graph(pool.compile_plan(t, work), 3)
        (row,) = closure.fresh_handoffs(t)
        self.assertEqual(row["status"], "unreturned")
        self.assertEqual(row["assignment"], "AS:" + self.key)
        self.assertEqual(row["receipts"][0]["event"], n)
        self.assertEqual(row["latest_limit"]["kind"], "dependency")
        self.assertNotIn("secret", str(row))
        self.assertFalse(t.messages)
        self.assertFalse(closure.handoff(t, "B", t.package["B"])["receipts"])
        t.emit("context_presented", "A")
        self.assertFalse(closure.fresh_handoffs(t))

    def test_revert_and_final_choice(self):
        t = self.t
        self.review()
        for final, expected in [(False, "implement"), (True, "integrate")]:
            state = dict(assignment={}, assignment_id="AS:P1", coordination={})
            closure.compile_view(t, "A", state, dict(audit_phase="repair", final_choice=final), [])
            self.assertEqual(state["primary_goal"], expected)
            self.assertEqual(
                state["evidence_board"]["pending_rechecks"][0]["priority"], "reverted_to_base"
            )
        t.current["A"] = "candidate"
        self.assertEqual(closure.tests(t, "A", "candidate", set())["failure_count"], 1)

    def test_mismatched_probe(self):
        self.review()
        e = self.t.events[-1]
        e["result"]["probe_blob"] = "custom"
        self.assertEqual(closure.receipt(e, "base")["signal"], "single")


class Imports(TestCase):
    def run_case(self, output, base=None):
        entry = dict(command="python -m pytest", runner="pytest")
        runs = [dict(tree="candidate", exit_code=1, output=output)]
        if base:
            runs.insert(0, base)
        return evidence.structured_check(
            dict(target="tests/test_thing.py", runs=runs, mode="compare"),
            entry,
            "candidate",
            "candidate",
        )

    def board(self, r):
        t = timeline()
        t.current["A"] = "candidate"
        t.emit(
            "check_result",
            "A",
            **{k: v for k, v in r.items() if k != "target"},
            test_target=r["target"],
        )
        return closure.tests(t, "A", "candidate", set())

    problem = "E   ModuleNotFoundError: No module named 'missing_fixture'\n"
    summary = "FAILED tests/test_thing.py::test_case - ModuleNotFoundError: No module named 'missing_fixture'\n1 failed in 0.21s"

    def test_no_downgrade_of_observed_regression(self):
        r = self.run_case(
            self.problem + self.summary, dict(tree="base", exit_code=0, output="1 passed in 0.02s")
        )
        self.assertTrue(r["import_issue"]["all_failures_identified"])
        self.assertEqual(self.board(r)["open_failures"][0]["signal"], "passed_to_failed")
        self.assertIn("regression", evidence.check_feedback(r)["note"])

    def test_import_is_not_repair_or_success(self):
        r = self.run_case(self.problem + self.summary)
        self.assertEqual(r["status"], "failed")
        self.assertEqual(self.board(r)["pending_rechecks"][0]["priority"], "import_needs_diagnosis")
        self.assertFalse(self.board(r)["open_failures"])
        self.assertIn("fixture", evidence.check_feedback(r)["note"])

    def test_mixed_or_incomplete_preserves_failure(self):
        for s in (
            self.problem + "E  AssertionError: wrong value\n2 failed in 0.02s",
            self.problem + self.summary.replace("1 failed", "2 failed"),
            "E   AssertionError: wrong\n1 failed in 0.02s",
        ):
            r = self.run_case(s)
            self.assertTrue(self.board(r)["open_failures"])

    def test_non_distinguishing_failure(self):
        r = self.run_case(
            "1 failed in 0.1s", dict(tree="base", exit_code=1, output="1 failed in 0.2s")
        )
        self.assertEqual(self.board(r)["pending_rechecks"][0]["priority"], "baseline_also_failed")
