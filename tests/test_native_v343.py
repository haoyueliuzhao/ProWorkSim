from unittest import TestCase
from pathlib import Path
import json
from proworksim_coding.coordination import fixed
from proworksim_coding.temporal import Timeline
from proworksim_coding.organization import validate, monitor, dependencies, contribution
from proworksim_coding.graph_window import GraphWindow


def action(name, **kw):
    params = dict(focus="coverage", next="none", focus_events=[])
    if name in ("BUILD", "CHANGE"):
        params.update(
            mode="rebuild" if name == "BUILD" else "patch", team=[], integrator="A", pause=[]
        )
    if name == "ABSTAIN":
        params = {}
    params.update(kw)
    fn = dict(name=name, arguments=json.dumps(params))
    return dict(
        choices=[dict(finish_reason="tool_calls", message=dict(tool_calls=[dict(function=fn)]))]
    )


def member(m, role="verify", **kw):
    return dict(dict(member=m, role=role, scope=[], check="none", contacts=[], after="none"), **kw)


class Organization(TestCase):
    def setUp(self):
        self.t = Timeline(
            dict(
                issue="public",
                requirements={"R1": "first", "R2": "second"},
                base_tree="base",
                unified=True,
                verification=True,
            )
        )
        self.ctrl = GraphWindow("O", Path("."))

    def test_one_to_four(self):
        for n in range(1, 5):
            rows = [member("A", "implement")] + [member(m) for m in "BCD"[: n - 1]]
            d = validate(action("BUILD", team=rows), self.t, [])
            self.assertEqual(len(d["plan"]["team"]), n)

    def test_joint_edit(self):
        t = self.t
        t.graph(fixed(), 1)
        rows = [
            member("A", "diagnose", contacts=["C"], scope=["R1"]),
            member("B", "implement", contacts=["C"], scope=["R2"]),
            member("C", check="integrated", after="B"),
        ]
        d = validate(action("CHANGE", team=rows, integrator="B", next="C"), t, [])
        self.assertEqual(set(d["dims"]), {f"D{i}" for i in range(8)})
        self.ctrl.apply(t, d)
        self.assertEqual(t.queue, ["B", "C"])
        self.assertEqual(t.plan["integrator"], "B")
        self.assertEqual(self.ctrl.state, "TRANSITIONING")
        for m in ["B", "C", "A"]:
            self.ctrl.record(t, m, dict(graph_request="id", graph_version=2))
        self.assertEqual(self.ctrl.state, "ACTIVE")

    def test_keep_abstain(self):
        t = self.t
        t.graph(fixed(), 1)
        self.ctrl.apply(t, validate(action("KEEP", next="B"), t, []))
        self.assertEqual(t.queue, ["B"])
        self.assertEqual(t.graph_version, 1)
        self.assertEqual(validate(action("ABSTAIN", missing="cost"), t, [])["action"], "ABSTAIN")

    def test_illegal_edges_and_version(self):
        t = self.t
        t.graph(fixed(), 1)
        t.current["A"] = "edited"
        for a in [
            action("CHANGE", integrator="B"),
            action("CHANGE", team=[member("B", after="C")]),
            action("CHANGE", team=[member("A", "implement", after="B"), member("B", after="A")]),
            action("KEEP", focus_events=[999]),
        ]:
            with self.assertRaises(ValueError):
                validate(a, t, [])
        self.assertEqual(t.graph_version, 1)

    def test_pause_then_rejoin(self):
        t = self.t
        t.graph(fixed(), 1)
        self.ctrl.apply(
            t, validate(action("CHANGE", mode="rebuild", team=[member("A", "implement")]), t, [])
        )
        self.assertIn("B", t.suspended)
        self.ctrl.apply(t, validate(action("CHANGE", team=[member("B")]), t, []))
        self.assertNotIn("B", t.suspended)
        t.current["B"] = "private"
        with self.assertRaises(ValueError):
            validate(action("CHANGE", mode="rebuild", team=[member("A", "implement")]), t, [])

    def test_dependency_requires_return(self):
        t = self.t
        t.graph(fixed(), 1)
        t.current["A"] = "v2"
        t.send(
            dict(
                id="F1",
                author="A",
                recipient="B",
                tree="v2",
                digest="hash",
                message="review",
                sent_at=0,
            )
        )
        t.seen("F1", "B", "worker-request")
        t.emit("check_result", "B", tree="base", status="passed", test_target="x")
        self.assertIsNone(dependencies(t)[0]["checked"])
        exact = t.emit("check_result", "B", tree="v2", status="failed", test_target="x")
        self.assertIsNone(dependencies(t)[0]["resolved"])
        delivered = t.emit("evidence_presented", "A", sources=[exact])
        self.assertEqual(dependencies(t)[0]["resolved"], delivered)
        t.emit("check_result", "B", tree="v2", status="failed", test_target="x")
        self.assertEqual(contribution(t)["B"]["repeat_check"], 1)
        self.assertEqual(monitor(t, 500)["candidate"], "v2")
