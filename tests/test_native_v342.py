import json
from types import SimpleNamespace
from concurrent.futures import Future
from unittest import TestCase

from proworksim_coding.continuation import harvest
from proworksim_coding.public_checks import targets, ranked, check_public
from proworksim_coding.evidence import check_result, terminal_blocker
from proworksim_coding.temporal import Timeline
from proworksim_coding.coordination import fixed
from proworksim_coding.validation_window import ValidationWindow


class Verification(TestCase):
    def test_discover(self):
        files = [
            "tests/admin_xyz/tests.py",
            "tests/other/test_case.py",
            "src/admin_xyz.py",
            "tests/invalid/readme",
        ]
        self.assertEqual(
            ranked(targets(files, "django"), "src/admin_xyz.py")[0]["target"], "admin_xyz"
        )
        self.assertEqual(targets(files, "pytest"), ["tests/other/test_case.py"])
        self.assertEqual(targets(["sympy/tests/test_a.py"], "sympy"), ["sympy/tests/test_a.py"])
        self.assertTrue(
            check_public({}, "v0", "v1", "compare", "--bad", ["admin_xyz"])[0]["invalid"]
        )

    def test_blocker(self):
        entry = {"runner": "django"}
        cmd = "cd /testbed && python tests/runtests.py wrong 2>&1 | tail -60"
        for text, status in [
            ("Ran 0 tests in 0.0s", "no_cases"),
            ("unittest.loader._FailedTest", "invalid_target"),
            ("command timed out after", "timeout"),
            ("Ran 1 test in 0.0s\n\nOK", "unconfirmed"),
        ]:
            obs = dict(output=text, exit_code=0)
            initial = check_result(cmd, obs, "v", "v", entry)
            self.assertEqual(terminal_blocker(initial, cmd, obs, entry)["status"], status)

    def test_overlap(self):
        a, b = Future(), Future()
        a.set_result({"status": "paused"})
        jobs = {"A": a, "B": b}
        r = harvest(jobs, {"B": SimpleNamespace(testing=True)}, True)
        self.assertEqual(list(r), ["A"])
        self.assertEqual(jobs, {"B": b})
        b.set_result({"status": "finished"})
        self.assertEqual(harvest(jobs, {}, True)["B"]["status"], "finished")

    def test_axes(self):
        t = Timeline(
            dict(base_tree="base", requirements={"R1": "one"}, issue="example", verification=True)
        )
        t.graph(fixed(), 1)
        t.current.update(A="new", B="new")
        t.send(
            dict(
                id="F1",
                author="A",
                recipient="B",
                message="look",
                digest="hash",
                tree="new",
                sent_at=0,
            )
        )
        t.seen("F1", "B", "req")
        check = dict(
            runner="django",
            status="timeout",
            tests=None,
            tree="new",
            exit_code=-1,
            invocation="cmd",
        )
        t.step(
            dict(
                member="B",
                actions=[dict(tool="terminal")],
                turn_tokens=200,
                status="paused",
                visible={},
                before="new",
                after="new",
                check=check,
            )
        )

        class Fake:
            remaining = 999999

            def __init__(self):
                self.requests = []

            def __call__(self, m, w):
                self.requests.append(json.loads(w["messages"][1]["content"]))
                args = dict(
                    phase="validate",
                    handoff="open",
                    validity="at_risk",
                    window="room",
                    focus="verification",
                    schedule="none",
                )
                return dict(
                    id="xyz",
                    usage=dict(total_tokens=100),
                    choices=[
                        dict(
                            message=dict(
                                tool_calls=[
                                    dict(function=dict(name="KEEP", arguments=json.dumps(args)))
                                ]
                            )
                        )
                    ],
                )

        for auto in (True, False):
            for dynamic in (True, False):
                w = ValidationWindow(auto, dynamic)
                self.assertEqual(bool(w.context(t, "A", 999999)["automatic_peer_checks"]), auto)
                model = Fake()
                w.assess(t, model)
                w.assess(t, model)
                self.assertEqual(len(model.requests), int(dynamic))
                if dynamic:
                    self.assertEqual(bool(model.requests[0]["candidate_checks"]), auto)
                    self.assertEqual(t.events[-1]["decision"]["action"], "KEEP")
        t.current["A"] = "superseded"
        self.assertFalse(ValidationWindow(True, True).visible(t))
