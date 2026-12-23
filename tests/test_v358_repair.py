from unittest import TestCase
from unittest.mock import patch
import json

import test_structured
from test_native_v3562 import reply
from proworksim_coding import structured as s, delegation, evidence
from proworksim_coding.worker import recover_terminal


class Repair(TestCase):
    def test_same_window(self):
        for swap in (False, True):
            fixture = test_structured.Structured()
            fixture.setUp()
            t = fixture.t
            t.emit("adjustment_request", "A", "B", basis=1, problem="missing", request="1")
            calls = []

            def model(m, wire):
                calls.append(wire)
                state = json.loads(wire["messages"][1]["content"])
                self.assertEqual(state["bindable_inputs"], {"issue": "issue"})
                if len(calls) == 1:
                    return reply("REVISE", **dict(fixture.args, verification="candidate"))
                self.assertEqual(state["available_actions"], ["REVISE"])
                self.assertEqual(len(wire["tools"]), 1)
                if swap:
                    return reply("END", assignment_id="AS:P2")
                return reply("REVISE", **fixture.args)

            model.remaining = 3000000
            self.assertEqual(s.decide(t, model), None if swap else "REVISE")
            self.assertEqual(len(calls), 2)
            self.assertIn("B", t.package)
            self.assertEqual(t.graph_version, 1 if swap else 2)
            decisions = [e for e in t.events if e["event_type"] == "partner_decision"]
            self.assertEqual([e["attempt"] for e in decisions], [1, 2])
            self.assertEqual(len({e["source_event"] for e in decisions}), 1)

    def test_invalid_repair_only_once(self):
        fixture = test_structured.Structured()
        fixture.setUp()
        fixture.ask("REVISE", **dict(fixture.args, input_refs=["F999"]))
        self.assertEqual(
            [e["attempt"] for e in fixture.t.events if e["event_type"] == "partner_decision"],
            [1, 2],
        )
        self.assertEqual(fixture.t.graph_version, 1)

    def test_terminal_blocks(self):
        def event(i, actor="A", busy=True):
            return dict(
                event_id=i,
                actor=actor,
                project_version="v",
                event_type="check_result",
                status="not_run" if busy else "passed",
                terminal_busy=busy,
                method="terminal",
                invocation=str(i),
            )

        def blocks(items):
            return list(delegation.repeated_blocks(items, active_only=True))

        self.assertFalse(blocks([event(1), event(2, "B")]))
        self.assertEqual(len(blocks([event(1), event(2)])), 1)
        self.assertFalse(blocks([event(1), event(2), event(3, busy=False)]))
        for cmd in [
            dict(command=""),
            dict(command="q", is_input=True),
            dict(command="ls", reset=True),
        ]:
            r = reply("terminal", **cmd)
            log = []
            recover_terminal(r, 2, log)
            self.assertFalse(log)

    def test_untrusted_exit(self):
        entry = {"runner": "sympy"}

        def status(command, code):
            obs = dict(
                output="tests finished: 8 passed, 1 failed, 1 expected to fail", exit_code=code
            )
            r = evidence.check_result(command, obs, "v", "v", entry)
            return evidence.terminal_blocker(r, command, obs, entry)

        direct = "timeout 60 python bin/test a 2>&1"
        self.assertEqual(status(direct, 1)["status"], "failed")
        self.assertEqual(status(direct, 124)["status"], "timeout")
        piped = status(direct + " | head", 0)
        self.assertEqual(piped["status"], "reported_failure")
        self.assertFalse(evidence.check_feedback(piped)["counted"])

    def test_old_batch_counts(self):
        import native_v358 as queue

        with (
            patch.object(queue.pilot, "PROFILE", "v358r1a"),
            patch.object(queue, "active_parent_cards", return_value={0, 2, 3}),
            patch.object(queue, "admission", return_value=[0, 1, 2, 3, 4, 5]),
        ):
            self.assertEqual(queue.admit({}), [1, 4])
            self.assertEqual(queue.admit({0: None, 1: None}), [])
