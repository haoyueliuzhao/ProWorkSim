"""v357 invariants exercised through the controller, including invalid proposals."""

from unittest import TestCase
from unittest.mock import patch
import json

from test_native_v3562 import timeline, reply
from proworksim_coding import delegation as d
from proworksim_coding.experience import freeze, verified, retrieve
from proworksim_coding.records import project, validate_restore


class Controller(TestCase):
    def setUp(self):
        t = self.t = timeline()
        t.task.update(
            sfd="D",
            four_views=True,
            owner_feedback=True,
            work_gap=True,
            issue="original",
            panel3562="A1",
        )
        d.opening(t)
        self.args = dict(
            requirement="R1",
            question="Which entry point still differs?",
            expected_output="Example and limitations",
            inputs=["issue"],
            recipient="A",
            wait_for="none",
        )

    def propose(self, **changes):
        return d.proposed(
            self.t, "REASSIGN", dict(self.args, **changes), d.request(self.t, [], 3000000)
        )

    def bind(self, **kw):
        spec = self.propose(**kw)
        d.activate(self.t, "REASSIGN", spec, self.t.emit("partner_decision", "OSA"))

    def send(self, **details):
        t = self.t
        t.send(
            dict(
                id=f"F{len(t.messages) + 1}",
                message="a reported fact",
                author="A",
                recipient="B",
                tree=t.current["A"],
                sent_at=0,
                details=details,
            )
        )

    def test_task_identity(self):
        t = self.t
        original = t.package["B"]
        self.bind()
        self.assertNotEqual(original, t.package["B"])
        self.assertEqual(t.work[original]["status"], "superseded")
        self.assertEqual(t.package["A"], "P1")
        self.assertRaises(ValueError, self.propose, gap="boundary")
        validate_restore(t)
        t.plan["work"]["B"]["objective"] = "drift"
        self.assertRaises(ValueError, validate_restore, t)

    def test_schema_and_version(self):
        t = self.t
        wire = d.request(t, [], 4000000)
        self.assertIsNone(d.proposed(t, "KEEP", dict(reason="details"), wire))
        for change in [
            dict(inputs=["E999"]),
            dict(recipient="B"),
            dict(question="   "),
            dict(gap="candidate"),
            dict(inputs=[]),
            dict(reason="r", extra=True),
        ]:
            self.assertRaises(ValueError, self.propose, **change)
        t.graph_version += 1
        self.assertRaises(ValueError, d.proposed, t, "END_B", {}, wire)

    def test_wait_and_access(self):
        self.send()
        self.bind(wait_for="next_report")
        t = self.t
        d.wake(t)
        self.assertTrue(d.waiting(t))
        self.send()
        d.wake(t)
        self.assertFalse(d.waiting(t))
        self.assertEqual(t.plan["work"]["B"]["inputs"], ["issue", "F2"])
        self.assertEqual(
            d.filter_inputs(t, "B", [{"id": "F1"}, {"id": "F2"}], "id"),
            ([{"id": "F2"}], [{"id": "F1"}]),
        )
        self.assertEqual(d.filter_inputs(t, "A", [{"id": "F1"}], "id")[1], [])
        validate_restore(t)

    def test_claim_is_not_observation(self):
        self.send()
        t = self.t
        t.emit("check_result", "A", status="passed", tests=1, method="run", test_target="example")
        views = project(t.task, t.events, t.registry)
        self.assertEqual(
            views["evidence"][views["artifact"]["transfers"]["F1"]["claim"]]["kind"], "claim"
        )
        self.assertEqual(len(views["artifact"]["checks_by_tree"]["base"]), 1)
        self.assertNotIn("verified", views["task"])
        self.assertEqual(views["organization"]["active"], t.package)

    def test_rollback(self):
        t = self.t
        initial = json.dumps(t.events)
        real = t.graph

        def fail(*args):
            real(*args)
            raise RuntimeError("storage unavailable")

        with patch.object(t, "graph", fail):
            self.assertRaises(RuntimeError, d.activate, t, "END_B", None, 1)
        self.assertEqual(initial, json.dumps(t.events))
        validate_restore(t)

    def test_wait_cycle_and_retire(self):
        self.send(needs_input="report")
        self.assertRaises(ValueError, self.propose, wait_for="next_report")
        self.bind()
        t = self.t
        d.activate(t, "END_B", None, 1)
        self.assertEqual(t.package, {"A": "P1"})
        self.assertIn("F1", t.messages)
        self.assertFalse(d.evaluate(t, None))

    def test_late_reciprocal_request(self):
        t = self.t
        t.emit("independent_inspection", "B")
        self.bind(wait_for="next_candidate")
        self.send(needs_input="report")
        self.assertEqual(d.evaluate(t, None), "REASSIGN")
        self.assertFalse(d.waiting(t))

    def test_stale_candidate(self):
        t = self.t
        t.current["A"] = "candidate"
        t.send(
            dict(
                id="F1",
                message="candidate",
                author="A",
                recipient="B",
                tree="candidate",
                digest="patch",
                sent_at=0,
            )
        )
        wire = d.request(t, [], 3000000)
        self.bind(inputs=["F1"])
        t.current["A"] = "new"
        self.assertRaises(
            ValueError, d.proposed, t, "REASSIGN", dict(self.args, inputs=["F1"]), wire
        )
        self.assertRaises(ValueError, self.propose, inputs=["F1"])

    def test_block_episode(self):
        t = self.t

        def event(target):
            t.emit("check_result", "A", status="not_run", invocation=target, method="terminal")

        event("first")
        event("other")
        self.assertFalse(d.signals_due(t))
        event("first")
        self.assertEqual(len(d.signals_due(t)), 1)

        class Fake:
            remaining = 3000000

            def __call__(self, m, wire):
                return dict(reply("KEEP", reason="ongoing"), id="r")

        self.assertFalse(d.evaluate(t, Fake()))
        t.emit("independent_inspection", "B")
        self.assertEqual(d.evaluate(t, Fake()), "KEEP")
        event("first")
        self.assertFalse(d.signals_due(t))
        t.emit("check_result", "A", status="passed", tests=1, invocation="first", method="terminal")
        event("first")
        event("first")
        self.assertEqual(len(d.signals_due(t)), 1)

    def test_invalid_is_not_keep(self):
        t = self.t
        t.emit("independent_inspection", "B")
        self.send(needs_input="report")

        class Fake:
            remaining = 3000000

            def __call__(self, m, wire):
                return dict(reply("REASSIGN", reason="no question"), id="r")

        self.assertIsNone(d.evaluate(t, Fake()))
        self.assertEqual(t.events[-1]["status"], "rejected")
        self.assertEqual(t.graph_version, 1)

    def test_library(self):
        source = dict(
            instance="prior",
            operation="KEEP",
            execution="kept",
            version=1,
            terminal=dict(run_tokens=123, official_pass=False),
        )
        sources = {"old/E1": source}
        add = dict(
            operation="add",
            id="one",
            version=1,
            context="review",
            advice="KEEP",
            limit="late",
            sources=list(sources),
        )
        lib = freeze([add], sources)
        self.assertRaises(ValueError, verified, lib, "prior")
        self.assertRaises(ValueError, freeze, [add, dict(add, id="second")], sources)
        self.assertEqual(retrieve(lib, {"block"}), [])
        self.t.task["library"] = verified(lib, "probe")
        wire = d.request(self.t, [dict(kind="review")], 3000000)
        self.assertNotIn("official_pass", str(wire))
        self.assertNotIn("old/E1", str(wire))
        self.assertEqual(len(json.loads(wire["messages"][1]["content"])["optional_precedents"]), 1)
        second = dict(add, id="two", limit="not_used")
        merge = dict(add, operation="merge", merge=["two"], version=2)
        log = [add, second, merge, dict(merge, operation="edit", version=3, limit="cost")]
        self.assertEqual(len(freeze(log, sources)["entries"]), 1)
        self.assertFalse(
            freeze(log + [dict(operation="withdraw", id="one", version=4)], sources)["entries"]
        )

    def test_old_report_remains_addressable(self):
        for _ in range(9):
            self.send()
        self.assertEqual(self.propose(inputs=["F1"])["inputs"], ["F1"])

    def test_peer_discovery_without_running(self):
        from proworksim_coding.public_checks import public_contract, checked_public

        fn = {"parameters": {"properties": {}}}
        public_contract(fn, ["F1"], peer_search=True)
        data = dict(mode="find", target="query", finding="F1")
        self.assertIsNone(checked_public(fn["parameters"], data))
        self.assertIsNotNone(checked_public(fn["parameters"], dict(data, mode="run")))
        self.assertIsNotNone(checked_public(fn["parameters"], dict(data, finding="F2")))

    def test_repeated_block_cleared_before_assessment(self):
        t = self.t
        for status in ["not_run", "not_run", "passed"]:
            t.emit("check_result", "A", status=status, invocation="cmd", tests=1, method="terminal")
        self.assertFalse(d.signals_due(t))

    def test_prior_task_remains_excluded_on_withdrawal(self):
        prior = dict(instance="same", operation="KEEP", execution="kept", version=1, terminal={})
        add = dict(
            operation="add",
            id="entry",
            version=1,
            context="review",
            advice="KEEP",
            limit="late",
            sources=["id"],
        )
        lib = freeze([add, dict(operation="withdraw", id="entry", version=2)], {"id": prior})
        self.assertRaises(ValueError, verified, lib, "same")
