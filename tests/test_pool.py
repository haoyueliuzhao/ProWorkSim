"""Assignment and receipt invariants independent of any one issue."""

from unittest import TestCase
from test_native_v3562 import timeline
from proworksim_coding import pool
from proworksim_coding.incident_response import record


def spec(question):
    return dict(product="alternative", question=question, input_case="issue")


class PoolTests(TestCase):
    def setUp(self):
        t = self.t = timeline()
        t.task.update(pool="D", sfd="pool", four_views=True, structured=True, issue="issue")
        pool.opening(t)

    def test_menu(self):
        t = self.t
        menu = pool.registry(t, 5000000)
        self.assertEqual(set(menu), {"ADD_MEMBER", "KEEP"})
        with self.assertRaises(ValueError):
            menu["ADD_MEMBER"].schema.model_validate(dict(assignments=[spec("entrypoint")] * 4))
        with self.assertRaises(ValueError):
            pool.add(t, dict(assignments=[spec("cause"), spec("cause")]))
        work, new = pool.add(
            t, dict(assignments=[spec("cause"), spec("entrypoint"), spec("regression")])
        )
        t.graph(pool.compile_plan(t, work), 2)
        self.assertEqual(new, ["B", "C", "D"])
        self.assertNotIn("expected_output", pool.assignment_view(t, "C"))
        self.assertNotIn("ADD_MEMBER", pool.registry(t, 5000000))
        t.emit("independent_inspection", "C")
        self.assertEqual(pool.assignment_view(t, "C"), work["C"])
        self.assertNotIn("ROUTE", pool.registry(t, 5000000))
        with self.assertRaises(ValueError):
            pool.revise(t, dict(member="D", **spec("regression")))
        t.current["A"] = "new"
        self.assertEqual(pool.revise(t, dict(member="D", **spec("regression")))[1], ["D"])

    def test_execution_status(self):
        for raw, expected in [
            ("passed", "passed"),
            ("failed", "failed"),
            ("no_cases", "not_collected"),
            ("runner_error", "environment_error"),
            ("timeout", "timeout"),
            ("rejected", "not_executed"),
            ("probe_error", "probe_error"),
            ("possible_error", "unconfirmed"),
        ]:
            c = dict(tree="v1", status=raw, tests=1)
            self.assertEqual(pool.version_status(c, "v1"), expected)
            self.assertEqual(pool.version_status(c, "v2"), "stale_version")
        self.assertEqual(
            pool.version_status(dict(c, status="passed", tests=0), "v1"), "unconfirmed"
        )
        t = self.t
        t.last_action["A"] = t.emit("action", "A")
        record(
            t,
            "A",
            dict(
                check=dict(
                    tree="v1",
                    load_failure=dict(module="pytest", error="ImportError"),
                    target="tests",
                ),
                status="paused",
            ),
        )
        self.assertEqual(t.events[-1]["public_test"]["module"], "pytest")
        due = pool.triggers(t, 5000000)
        self.assertEqual({x["kind"] for x in due.values()}, {"start", "blocker"})
        t.emit("decision_window", "controller", keys=list(due))
        t.emit("organization_result", "controller", status="activated")
        self.assertFalse(pool.triggers(t, 5000000))

    def test_no_phantom_report(self):
        t = self.t
        team, _ = pool.add(t, dict(assignments=[spec("boundary")]))
        t.graph(pool.compile_plan(t, team), 2)
        pool.park(t, "B", "ended")
        pool.result_record(t, "B", "owner_export")
        self.assertEqual(
            [e["status"] for e in t.events if e["event_type"] == "assignment_result"],
            ["unreturned"],
        )
