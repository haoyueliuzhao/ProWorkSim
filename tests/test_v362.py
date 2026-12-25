"""Cross-layer controls for task identity, review failures and alternate investigations."""

from unittest import TestCase
from test_native_v3562 import timeline
from proworksim_coding import structured, work_product, incident_response as ir, evidence

ENTRY = dict(runner="sympy", command="cd /testbed && " + evidence.PYTHON + " bin/test")
MISSING = "Traceback (most recent call last):\nModuleNotFoundError: No module named 'example_missing'\ntests finished: 0 passed, 1 exceptions"
PASS = "tests finished: 2 passed"


def fixture_result(*rows):
    receipt = dict(
        mode="compare",
        target="tests/test_fixture.py",
        runs=[dict(tree=t, output=o, exit_code=c) for t, o, c in rows],
    )
    return evidence.structured_check(receipt, ENTRY, rows[-1][0], rows[-1][0])


class Review(TestCase):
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
        structured.base.opening(t)
        t.emit("independent_inspection", "B")

    def test_import_failure_keeps_sides_without_counting_twice(self):
        t = self.t
        check = fixture_result(("base", MISSING, 1), ("candidate", MISSING, 1))
        self.assertFalse(evidence.check_feedback(check)["counted"])
        for i in range(2):
            t.last_action["B"] = t.emit("action", "B", tools=["public_test"], tokens=10)
            ir.record(t, "B", dict(status="paused", artifact_reviews=[check]))
            signals = structured.signals(t)
            if i == 0:
                self.assertEqual(len(signals), 1)
                wire, _, _ = structured.state_for(t, signals, 2000000)
                self.assertIn("example_missing", str(wire["messages"]))
                t.emit("decision_window", "controller", keys=list(signals))
            else:
                self.assertNotIn("test_setup", [r["kind"] for r in signals.values()])
        self.assertEqual(ir.groups(t.events)[0]["count"], 2)
        self.assertEqual(
            ir.recent_setup(t.events)[0]["versions"], dict(baseline="base", checked="candidate")
        )

    def test_only_baseline_failed(self):
        check = fixture_result(("base", MISSING, 1), ("candidate", PASS, 0))
        feedback = evidence.check_feedback(check)
        self.assertTrue(feedback["counted"])
        self.assertIsNone(feedback["different_status"])
        self.assertEqual(list(feedback["setup_errors"]), ["baseline"])
        self.assertEqual(ir.load_incidents(dict(check=check))[0]["versions"], {"baseline": "base"})

    def test_zero_without_exception_and_assertion_are_not_missing_modules(self):
        for text, code in [
            ("tests finished: 0 passed", 0),
            (MISSING.replace("0 passed", "0 passed, 1 failed"), 1),
            (MISSING, -1),
        ]:
            check = fixture_result(("version", text, code))
            self.assertFalse(ir.load_incidents(dict(check=check)))

    def test_setup_does_not_copy_raw_text(self):
        check = fixture_result(
            ("base", "Traceback (most recent call last):\nRuntimeError: PRIVATE_TEXT", 1)
        )
        info = ir.load_incidents(dict(earlier_public_checks=[check]))
        self.assertEqual(info[0]["error"], "RuntimeError")
        self.assertNotIn("PRIVATE_TEXT", str(info))

    def test_alias_requires_exact_current_version(self):
        t = self.t
        t.current["A"] = "v"
        refs = {k: dict(kind="candidate", tree="v", source=i) for i, k in enumerate(("F1", "F2"))}
        spec = {}
        structured.bind(t, spec, ["F2", "F1"], refs)
        self.assertEqual(spec["inputs"], ["issue", "F2"])
        refs["F1"]["tree"] = "old"
        with self.assertRaises(ValueError):
            structured.bind(t, {}, ["F1", "F2"], refs)

    def test_rephrased_reproduction_but_not_new_evidence(self):
        t = self.t
        args = dict(
            product="counterexample",
            requirement_refs=["R1"],
            focus="Test the original issue on this candidate",
        )
        source = t.emit("partner_decision", "OSA", arguments=args)
        t.emit("partner_reassigned", "OSA", source=source, status="scheduled")

        def check(text):
            work_product.guard(t, dict(args, focus=text))

        with self.assertRaises(work_product.RepeatedWork):
            check("Run a reproduction of the reported problem")
        for focus in (
            "Test original issue for a regression",
            "Run reproduction with input -12",
            "Verify original issue with 'other-input'",
            "Test original problem via tests/test_case.py",
            "Isolate a different stage",
        ):
            check(focus)
        t.emit(
            "check_result", "B", tree=t.current["A"], status="passed", tests=2, invocation="fresh"
        )
        check("Run a reproduction of the reported problem")

    def test_setup_on_changed_version_reopens_assessment(self):
        t = self.t
        for tree in ("v1", "v2"):
            result = fixture_result(("base", MISSING, 1), (tree, MISSING, 1))
            t.last_action["B"] = t.emit("action", "B", tools=["public_test"], tokens=100)
            ir.record(t, "B", dict(status="paused", artifact_reviews=[result]))
            signals = structured.signals(t)
            setups = [x for x in signals.values() if x["kind"] == "test_setup"]
            self.assertEqual([x["versions"]["checked"] for x in setups], [tree])
            t.emit("decision_window", "controller", keys=list(signals))

    def test_alternative_keeps_public_scope_while_holding_new_conclusion(self):
        t = self.t
        t.current["A"] = "v1"
        t.messages["F1"] = dict(author="A", recipient="B", tree="v1", sent=1, patch=True)
        args = work_product.derive(
            dict(
                assignment_id="AS:" + t.package["B"],
                product="alternative",
                focus="owner guess",
                input_refs=["issue", "F1"],
                requirement_refs=["R1"],
            )
        )
        pre = dict(
            owner_tree="v1",
            last_event=len(t.events) - 1,
            organization_version=t.graph_version,
            bindings=dict(t.package),
        )
        spec = structured.revision(t, "REVISE", args, pre, 3000000)
        self.assertEqual(spec["inputs"], ["issue"])
        self.assertNotIn("owner guess", str(spec))
        t.plan["work"]["B"] = spec
        delivered, held = structured.base.filter_inputs(t, "B", [dict(id="F1")], "id")
        self.assertEqual(delivered, [])
        self.assertEqual(held, [dict(id="F1")])
        structured.bind(t, spec, ["issue", "F1"], structured.base.materials(t))
        delivered, held = structured.base.filter_inputs(t, "B", held, "id")
        self.assertEqual(delivered, [dict(id="F1")])
