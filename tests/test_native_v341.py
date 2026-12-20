import json
from unittest import TestCase
from proworksim_coding.coordination import fixed
from proworksim_coding.temporal import Timeline
from proworksim_coding.windows import selection, execute, wire, parse, validity, dependencies


class Windows(TestCase):
    def setUp(self):
        self.t = t = Timeline(
            dict(issue="public", base_tree="old", requirements={"R1": "behavior"})
        )
        t.graph(fixed(), 1)
        t.step(
            dict(
                member="A",
                actions=[dict(tool="terminal")],
                before="old",
                after="new",
                turn_tokens=200,
                status="paused",
                visible={},
            )
        )
        t.send(
            dict(
                author="A",
                recipient="B",
                tree="new",
                id="F1",
                sent_at=0,
                message="claimed passed",
                digest="hash",
            )
        )

    def test_same_input_except_history(self):
        variants = []
        for arm in ["T0", "T1", "T2"]:
            w = wire(self.t, 100000, arm)
            body = json.loads(w["messages"][1]["content"])
            body.pop("history")
            w["messages"][1]["content"] = body
            variants.append(w)
        self.assertEqual(variants[0], variants[1])
        self.assertEqual(variants[0], variants[2])

    def test_read_then_route(self):
        t = self.t
        self.assertFalse(dependencies(t, 100000)["handovers"]["F1"]["available"])
        self.assertNotIn("return_B", selection(t, 100000))
        t.seen("F1", "B", "call1")
        opt = selection(t, 100000)["return_B"]
        self.assertEqual(opt["order"], ["B", "B", "A"])
        self.assertNotIn("return_B", selection(t, 99))
        self.assertIn("D5", execute(t, opt, 100000))
        self.assertEqual(t.work[t.package["B"]]["target"], "new")
        self.assertEqual(t.current["B"], "old")
        self.assertFalse(dependencies(t, 100000)["checked_versions"])

    def test_scope(self):
        e = {"receipt": "real", "tested_tree": "old", "impact_scope": ["a"]}
        self.assertEqual(validity(e, "new", ["b"]), "unknown_effect")
        e["complete_scope"] = True
        self.assertEqual(validity(e, "new", ["a"]), "recheck")
        self.assertEqual(validity(e, "new", ["b"]), "scope_preserved")
        self.assertEqual(validity({"tested_tree": "new"}, "new"), "unconfirmed")

    def test_mixed_rejected(self):
        w = wire(self.t, 100000, "T2")
        decision = dict(
            phase="validate",
            handoff="open",
            validity="at_risk",
            window="room",
            focus="coverage",
            schedule="none",
        )

        def answer():
            fn = dict(name="KEEP", arguments=json.dumps(decision))
            return dict(choices=[dict(message=dict(tool_calls=[dict(function=fn)]))])

        self.assertEqual(parse(answer(), w)["operation"], "none")
        decision["option"] = "pause_B"
        with self.assertRaises(ValueError):
            parse(answer(), w)


class Activation(TestCase):
    def test_late_request_does_not_activate(self):
        from proworksim_coding.coordination_window import Window

        t = Timeline(dict(issue="public", base_tree="old", requirements={"R1": "behavior"}))
        t.graph(fixed(), 1)
        ctrl = Window()
        self.assertTrue(ctrl.due(t, 200000))
        ctrl.start(t, "sequence_B_A", 200000)
        self.assertEqual(ctrl.state, "TRANSITIONING")
        self.assertFalse(ctrl.due(t, 200000))
        ctrl.record(t, "B", dict(graph_request=None))
        self.assertEqual(ctrl.order, ["B", "A"])
        ctrl.record(t, "B", dict(graph_request="request", graph_version=1))
        ctrl.record(t, "A", dict(graph_request="request2", graph_version=2))
        self.assertEqual(ctrl.state, "INCOMPLETE")

    def test_ordinary_work_does_not_repeat_osa(self):
        from proworksim_coding.coordination_window import Window

        t = Timeline(dict(issue="public", base_tree="old", requirements={"R1": "behavior"}))
        t.graph(fixed(), 1)
        ctrl = Window()
        ctrl.start(t, "none", 200000)
        t.step(
            dict(
                member="A",
                actions=[dict(tool="terminal")],
                before="old",
                after="old",
                turn_tokens=100,
                status="paused",
                visible={},
            )
        )
        self.assertFalse(ctrl.due(t, 200000))
        t.step(
            dict(
                member="A",
                actions=[dict(tool="terminal")],
                before="old",
                after="new",
                turn_tokens=100,
                status="paused",
                visible={},
            )
        )
        self.assertTrue(ctrl.due(t, 200000))
        self.assertFalse(ctrl.due(t, 200000))


class Applications(TestCase):
    def test_application_only(self):
        from proworksim_coding.application import applied_snapshot

        digest = "a" * 64
        path = "/tmp/pws-share-example/" + digest + ".patch"
        self.assertEqual(applied_snapshot("git apply " + path + " 2>&1"), digest)
        self.assertEqual(applied_snapshot("cd /testbed && git apply " + path), digest)
        self.assertEqual(applied_snapshot("git apply " + path + " && git diff --stat"), digest)
        for command in [
            "git apply " + path + " || git diff --stat",
            "git apply " + path + " && git diff --stat && echo extra",
            "git apply --check " + path + " && git diff --stat",
            "git apply --check " + path,
            "git apply " + path + " 2>&1 || true",
            "cat " + path,
            "echo git apply " + path,
            "git apply " + path + "\nexit 0",
        ]:
            self.assertIsNone(applied_snapshot(command))
