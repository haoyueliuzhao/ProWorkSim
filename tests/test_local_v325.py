from unittest import TestCase
from proworksim import software_team_v325 as t

A, B, C = "member_001", "member_002", "member_003"


class Decisions(TestCase):
    def test_six_dispositions(self):
        model = [dict(phase="organization", menu={"available": ["p"]})]
        for status in ["KEEP", "ABSTAIN", "CHANGE"]:
            with self.subTest(status=status):
                row = t.finalize_decision(
                    dict(status=status, version_before=1, version_after=2, completed=["x"]),
                    model,
                    [1],
                )
                self.assertEqual((row["status"], row["disposition_source"]), (status, "model"))
        self.assertEqual(
            t.finalize_decision(dict(status="invalid_decision"), model, [1])["status"], "INVALID"
        )
        self.assertEqual(
            t.finalize_decision(dict(status="unassessed_budget"), [], [])["status"], "NOT_EVALUATED"
        )
        empty = t.finalize_decision(dict(status="KEEP"), [dict(phase="no_feasible_change")], [])
        self.assertEqual((empty["status"], empty["attempts"]), ("NO_FEASIBLE_CHANGE", 0))
        with self.assertRaises(ValueError):
            t.finalize_decision(dict(status="KEEP"), model, [])

    def test_available_not_just_registered(self):
        state = {A: "live", B: "live", C: "paused", "x": "retired"}
        life = t.lifecycle(state, {A})
        self.assertEqual(life, {A: "ACTIVE", B: "UNAVAILABLE", C: "PAUSED", "x": "EXITED"})
        for m in [B, C, "x"]:
            c = dict(operations=[dict(operation="TURN", member=m)], producer=m, consumer=A)
            self.assertFalse(t.feasible(c, life, {}))
            c["operations"].insert(0, dict(operation="RESUME", member=m))
            self.assertEqual(t.feasible(c, life, {}), m == C)
        add = dict(
            operations=[dict(operation="JOIN", member=C), dict(operation="TURN", member=C)],
            producer=C,
            consumer=A,
        )
        self.assertTrue(t.feasible(add, {A: "ACTIVE", B: "ACTIVE"}, {}))

    def test_old_evidence_does_not_reverse_owner(self):
        f = t.Fit()
        g = dict(
            members={A: "live", B: "live"},
            version=1,
            work={"t": dict(owner=A, children=[], completed=False, dependencies=[])},
        )

        def step(i, action, signal=None):
            return f.update(
                g,
                i,
                dict(worker_id=A, decision=dict(action=action), response=dict(ok=True)),
                None,
                signal,
                [],
                ["1"],
            )

        first = step(1, "read_file", dict(type="incident", reason=["failure"]))
        f.feedback(
            {},
            dict(
                status="CHANGE",
                version_after=2,
                completed=[dict(operation="OWNER", member=B, task="t")],
            ),
        )
        g["work"]["t"]["owner"] = B
        g["version"] = 2
        stale = step(2, "staff_wait")
        plan = dict(
            producer=A, consumer=B, operations=[dict(operation="OWNER", member=A, task="t")]
        )
        self.assertFalse(t.feasible(plan, {A: "ACTIVE", B: "ACTIVE"}, stale))
        new = step(3, "read_file", dict(type="incident", reason=["new_conflict"]))
        self.assertTrue(t.feasible(plan, {A: "ACTIVE", B: "ACTIVE"}, new))
        self.assertIn("unchanged_predecessors", first)

    def test_test_scope(self):
        ref = dict(object_id="a", version_id="v2")
        spec = {"p": {"requirements": ["R1"], "input": "x", "expected": "y"}}
        item = dict(
            worker_id=A,
            source_reference=ref,
            execution_status="PASSED",
            test_sequence=1,
            executed_case_count=0,
        )

        def state(**kw):
            return t.evidence.coverage(ref, [{**item, **kw}], spec)["receipts"][0]["state"]

        self.assertEqual(state(), "NOT_CHECKED")
        self.assertEqual(state(executed_case_count=2), "UNMAPPED")
        self.assertEqual(state(source_reference={**ref, "version_id": "v1"}), "STALE")
        claims = [
            dict(
                requirement_id="R1",
                check_path="p",
                matched_nodes={"n": "failed"},
                public_input="x",
                expected_result="y",
            )
        ]
        x = dict(
            selected_files=["p"],
            requirement_claims=claims,
            execution_status="FAILED",
            executed_case_count=1,
        )
        self.assertEqual(state(**x), "COUNTEREVIDENCE")
        self.assertEqual(state(**x, on_baseline_content=True), "BASELINE_REPRODUCED")
        claims[0]["matched_nodes"] = {"n": "passed"}
        x.update(execution_status="PASSED")
        self.assertEqual(state(**x), "CANDIDATE_CHECKED")
        claims[0]["oracle_verified"] = True
        self.assertEqual(state(**x), "PARTIALLY_SUPPORTED")
        control = dict(
            status="compared", reference_tree="old", examples=dict(failure_to_pass=["n"])
        )
        self.assertEqual(
            state(
                **x,
                tree_hash="new",
                baseline_comparison=dict(candidate_tree="new", test_file_control=control),
            ),
            "DISCRIMINATING_PASS",
        )
