from unittest import TestCase
from test_native_v3562 import timeline
from proworksim_coding import closure, evidence, pool, progress, stage_prompt


class ReceiptTest(TestCase):
    def setUp(self):
        t = self.t = timeline()
        t.task.update(pool="D", four_views=True, structured=True, issue="issue")
        pool.opening(t)
        work, _ = pool.add(t, dict(assignments=[dict(job="cause", input_case="issue")]))
        t.graph(pool.compile_plan(t, work), 2)
        t.emit("independent_inspection", "B")

    def test_pause_is_not_end(self):
        t = self.t
        t.emit(
            "action",
            "B",
            tools=["terminal"],
            tokens=7000,
            exit_codes=[1],
            private_text="do not show",
        )
        t.emit("execution_incident", "B", status="timeout")
        r = progress.receipt(t, "B", t.package["B"], "paused")
        t.emit("work_paused", "B", "A", status="paused", handoff=r)
        self.assertEqual(closure.fresh_handoffs(t)[0]["tools"], {"terminal": 1})
        self.assertNotIn("do not show", str(r))
        t.emit("context_presented", "A")
        pool.result_record(t, "B", "finished")
        pool.result_record(t, "B", "owner_export")
        self.assertEqual([v["reason"] for v in closure.fresh_handoffs(t)], ["finished"])

    def test_no_credit_for_report(self):
        t = self.t
        t.emit("action", "B", tools=["share"], tokens=190000)
        t.emit("send", "B", "A", mode="explicit")
        self.assertEqual(closure.activity(t, "B")["since_output"], 190000)

    def test_auxiliary_change_retains_failure(self):
        t = self.t
        t.current["A"] = "new"
        t.registry["current_files"]["A"] = {"a.py": "1", "a.py.bak": "3"}
        t.registry["items"]["V1"] = dict(tree="old", files={"a.py": "1"})
        t.emit(
            "check_result",
            "A",
            tree="old",
            tests=1,
            status="failed",
            invocation="i",
            test_target="a",
        )
        self.assertEqual(
            closure.tests(t, "A", "new", set())["open_failures"][0]["applicability"],
            "auxiliary_only",
        )
        self.assertTrue(stage_prompt.receipts(t, "A")["failed_here"])

    def test_same_input_and_final_version(self):
        t = self.t
        n = t.emit(
            "artifact_review",
            "B",
            "F1",
            tree="old",
            audience=["A"],
            status="failed",
            result=dict(status="failed", target="x", invocation="i", tests=2),
        )
        t.emit("context_presented", "A", visible_evidence_ids=["E" + str(n)])
        t.emit("produced", "A", tree="fix")
        a = t.emit(
            "check_result",
            "A",
            tree="fix",
            test_target="x",
            invocation="i",
            status="passed",
            tests=2,
        )
        t.emit(
            "check_result",
            "A",
            tree="later",
            test_target="x",
            invocation="other",
            status="passed",
            tests=2,
        )

        def dep():
            return list(progress.dependencies(t.events, "base", "later"))[0]

        self.assertEqual(dep()["first_pass"], a)
        self.assertIsNone(dep()["final_check"])
        t.emit(
            "check_result",
            "A",
            tree="later",
            test_target="x",
            invocation="i",
            status="failed",
            tests=2,
        )
        self.assertEqual(dep()["final_check"], "failed")

    def test_different_blobs(self):
        rec = dict(
            method="compare",
            tree="new",
            invocation="x",
            tests=1,
            status="passed",
            probe_blob="a",
            reference=dict(tree="old", invocation="x", tests=1, status="failed", probe_blob="b"),
        )
        self.assertEqual(evidence.check_feedback(rec)["comparison"], "unconfirmed")
        rec["reference"]["probe_blob"] = "a"
        self.assertEqual(evidence.check_feedback(rec)["comparison"], "failed_to_passed")


class LibraryTest(TestCase):
    def sample(self):
        from proworksim_coding.experience import digest

        pack = {"events": [{"event_id": 1}, {"event_id": 3}]}
        card = dict(
            events=[1, 3],
            trigger="blocked",
            action="Act",
            observation="Observation",
            expected="Result",
            unless="Limit",
        )
        return {"t": dict(packet=pack, card=card)}, dict(
            id="L1",
            op="add",
            packet="t",
            binding=digest([pack, card]),
            factual=True,
            rationale="Checked",
            actionable=1,
            scope=1,
            novel=2,
        )

    def test_facts_not_automatic(self):
        from proworksim_coding.lesson_store import freeze, project, feedback

        sources, review = self.sample()
        book = freeze("G1", "teacher", "v1", sources, [review])
        self.assertNotIn("observation", project(book, "G1")[0])
        with self.assertRaises(ValueError):
            project(book, "G2")
        with self.assertRaises(ValueError):
            freeze("G1", "teacher", "v1", sources, [dict(review, factual=False)])
        with self.assertRaises(ValueError):
            feedback(
                book,
                [dict(id="L1", run=1, book=book["digest"], stage="presentation", impact="helpful")],
            )
        sources["t"]["card"]["events"] = [1, 4]
        with self.assertRaises(ValueError):
            freeze("G1", "teacher", "v1", sources, [review])

    def test_conflict(self):
        from proworksim_coding.lesson_store import freeze, project

        sources, review = self.sample()
        book = freeze("G1", "teacher", "v1", sources, [review, dict(op="withdraw", id="L1")])
        self.assertEqual([], project(book, "G1"))
