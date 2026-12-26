"""Guard against stale signals, material leaks and duplicate public-test work."""

from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from proworksim_coding import closure as view, public_checks as checks, runtime_contract as contract


class Closure(TestCase):
    def setUp(self):
        self.t = SimpleNamespace(
            task=dict(base_tree="base", requirements={"R1": "issue"}, pool="D", sfd="pool"),
            events=[],
            messages={},
            current={"A": "new", "B": "base"},
            package={"A": "P1", "B": "P3"},
            registry=dict(
                items={"V1": dict(tree="old", files={"src/a.py": "a"})},
                current_files={"A": {"src/a.py": "b"}},
            ),
        )

    def add(self, typ, who="A", **kw):
        self.t.events.append(
            dict(
                event_type=typ,
                actor=who,
                event_id=len(self.t.events) + 1,
                work_package=self.t.package[who],
                **kw,
            )
        )

    def check(self, snapshot, status, inv="x", n=2):
        self.add(
            "check_result",
            project_version=snapshot,
            status=status,
            invocation=inv,
            tests=n,
            test_target="a",
            reference=dict(tree="base", status="passed", tests=n, invocation=inv),
        )

    def board(self):
        return view.tests(self.t, "A", "new", set())

    def state(self, m):
        return dict(
            assignment={},
            assignment_id="AS:" + self.t.package[m],
            coordination=dict(delivery_phase="working"),
        )

    def test_changed_source_needs_recheck_not_automatic_repair(self):
        self.check("old", "failed")
        self.check("new", "passed", "y")
        self.check("new", "passed", n=0)
        self.check("base", "passed")
        s = self.state("A")
        s["coordination"]["delivery_phase"] = "owner_review"
        g = view.compile_view(self.t, "A", s, dict(audit_phase="integrate"), [])
        self.assertEqual(s["primary_goal"], "integrate")
        self.assertFalse(self.board()["open_failures"])
        self.assertEqual(g.count("Current objective:"), 1)
        self.assertEqual(
            self.board()["pending_rechecks"][0]["applicability"], "source_changed_retest"
        )
        self.check("new", "passed")
        self.assertFalse(self.board()["pending_rechecks"])

    def test_current_regression_wins_over_early_closeout(self):
        self.check("new", "failed")
        # A newer failure on another branch may not shadow this exact one.
        self.check("old", "failed")
        s = self.state("A")
        s["coordination"]["delivery_phase"] = "owner_review"
        view.compile_view(self.t, "A", s, dict(audit_phase="integrate"), [])
        self.assertEqual(s["primary_goal"], "repair")
        self.assertEqual(s["evidence_board"]["priority_evidence"], 1)

    def test_backup(self):
        self.t.registry["current_files"]["A"] = {"src/a.py": "a", "src/a.py.backup": "b"}
        self.check("old", "failed")
        self.assertEqual(self.board()["open_failures"][0]["applicability"], "auxiliary_only")

    def test_both_pass_and_final(self):
        self.check("new", "passed")
        for closing, expected in [(False, "challenge"), (True, "integrate")]:
            s = self.state("A")
            view.compile_view(
                self.t, "A", s, dict(audit_phase="integrate", final_choice=closing), []
            )
            self.assertEqual(s["primary_goal"], expected)
            self.assertIn("coverage_limit", s["evidence_board"])

    def test_private_and_rebinding(self):
        self.t.messages = {"F0": dict(recipient="B"), "F1": dict(recipient="C")}
        for f in self.t.messages:
            self.add("pool_input", "B", target=f)
        self.assertFalse(view.bindings(self.t, "B"))
        self.add("independent_inspection", "B")
        self.assertEqual(view.bindings(self.t, "B"), {"F0"})
        self.t.package["B"] = "P9"
        self.assertFalse(view.bindings(self.t, "B"))
        self.add("pool_input", "B", target="F0")
        self.assertEqual(view.bindings(self.t, "B"), {"F0"})

    def test_progress(self):
        self.add("action", tools=["terminal"])
        self.add("file_view_attempt", path="a")
        self.assertEqual(view.activity(self.t, "A")["state"], "investigating")
        self.check("new", "passed")
        self.assertEqual(view.activity(self.t, "A")["state"], "new_result")
        self.add("execution_incident")
        self.check("new", "passed")
        self.assertEqual(view.activity(self.t, "A")["state"], "blocked")

    def test_blank_only(self):
        cap = dict(finish=True, decline=True)

        def retry(**kw):
            return contract.retry_empty_choice(
                dict(choices=[dict(finish_reason="stop", message=dict(role="assistant", **kw))]),
                cap,
            )

        self.assertTrue(retry(content=None))
        self.assertFalse(retry(content="I decline"))
        self.assertFalse(retry(tool_calls=[{"name": "decline"}]))
        self.assertFalse(retry(refusal="no"))
        cap["finish"] = False
        self.assertFalse(retry(content=None))

    def test_cache(self):
        cache = {}

        def run(probe):
            return checks.bounded_public(
                cache,
                dict(command="pytest", runner="pytest"),
                "base",
                "new",
                "compare",
                "a",
                ["a"],
                seconds=90,
                local_probe_tree=probe,
                request=1,
            )

        with (
            patch.object(checks, "check_public", return_value=({"target": "a"}, {})) as runner,
            patch.object(checks, "structured_check", return_value=dict(status="passed", tests=2)),
        ):
            run("probe1")
            self.assertTrue(run("probe1")[1]["reused"])
            run("probe2")
            self.assertEqual(runner.call_count, 2)
