"""Discovery is not execution. A receipt never proves more than its target and version."""

import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from proworksim_coding.evidence import (
    check_feedback,
    check_result,
    recent_verification,
    terminal_blocker,
)
from proworksim_coding.owner_feedback import work_gap
from proworksim_coding.public_checks import check_public, ranked, symbol_hits, targets


class Verification(TestCase):
    def test_versioned_search(self):
        with TemporaryDirectory() as tmp:

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=tmp, text=True).strip()

            git("init", "-q")
            for name, content in [
                ("many", "render_page()\n" * 10),
                ("specific", "def test_render_page_on_empty(): pass\n"),
                ("unrelated", "def test_unrelated(): pass\n"),
            ]:
                folder = Path(tmp) / "tests" / name
                folder.mkdir(parents=True)
                (folder / "test_views.py").write_text(content)
            git("add", "tests")
            tree = git("write-tree")
            (Path(tmp) / "tests/specific/test_views.py").write_text("")
            labels = ["specific", "many", "unrelated"]
            self.assertEqual(
                [i["target"] for i in symbol_hits(labels, "render_page", tree, "django", root=tmp)],
                ["specific", "many"],
            )
            self.assertFalse(symbol_hits(labels, "render_page; false", tree, "django", root=tmp))
            self.assertFalse(symbol_hits(["unrelated"], "render_page", tree, "django", root=tmp))

    def test_no_repository_only_hits(self):
        names = ["lib/repo/tests/test_ab.py", "lib/repo/tests/test_cd.py"]
        self.assertFalse(ranked(names, "lib/repo/xy.py"))
        self.assertEqual(ranked(names, "lib/repo/cd.py")[0]["target"], names[1])
        self.assertFalse(ranked(names, "unknown_function"))
        self.assertFalse(targets(["tests/--help/test_x.py"], "django"))

    def test_no_automatic_substitution(self):
        with patch("proworksim_coding.public_checks.execute_public") as run:
            record, visible = check_public(
                {}, "old", "now", "run", "test_ab.py::case", ["tests/test_ab.py"]
            )
            self.assertTrue(record["invalid"])
            self.assertFalse(visible["executed"])
            self.assertEqual(visible["available"][0]["target"], "tests/test_ab.py")
            run.assert_not_called()

    def test_busy_terminal_cannot_reuse_previous_output(self):
        command = "pytest test_x.py"
        entry = {"runner": "pytest"}
        obs = dict(terminal_busy=True, output_tail="3 passed in 1.5s", exit_code=0)
        r = terminal_blocker(check_result(command, obs, "a", "a", entry), command, obs, entry)
        self.assertEqual(r["status"], "not_run")
        self.assertFalse(check_feedback(r)["counted"])

    def test_no_unbound_comparison(self):
        ref = dict(tree="before", tests=2, status="failed", invocation="same")
        r = dict(
            method="compare",
            tree="after",
            tests=2,
            status="passed",
            invocation="same",
            reference=ref,
        )
        self.assertTrue(check_feedback(r)["different_status"])
        for edit in [
            dict(tree="before"),
            dict(tests=0),
            dict(status="runner_error"),
            dict(invocation="other"),
            dict(invocation=None),
        ]:
            self.assertIsNone(check_feedback(r | edit)["different_status"])

    def test_peer_check_scope_and_error_repetition(self):
        def event(i, tree, status, n):
            return dict(
                event_id=i,
                actor="B",
                event_type="check_result",
                project_version=tree,
                method="run",
                test_target="private_label",
                invocation="inv",
                status=status,
                tests=n,
            )

        t = SimpleNamespace(
            task={"base_tree": "base"},
            registry={"current_files": {}},
            messages={},
            current={"A": "v", "B": "v"},
            events=[
                event(1, "v", "passed", 4),
                event(2, "v", "no_cases", 0),
                event(3, "v", "no_cases", 0),
            ],
        )
        r = recent_verification(t, "B")
        self.assertEqual(r["consecutive_same_outcomes"], 2)
        self.assertFalse(r["counted"])
        gap = work_gap(t)
        self.assertEqual(gap["current_obstacles"], {"no_cases": 2})
        self.assertEqual(gap["last_counted_by_member"], {"B": 1})
        self.assertNotIn("private_label", str(gap))
        t.current["A"] = "v2"
        self.assertFalse(work_gap(t)["latest_receipts"])
        t.current["B"] = "v2"
        self.assertFalse(recent_verification(t, "B")["on_local_tree"])

    def test_zero_passes_and_one_failure(self):
        report = check_result(
            "python bin/test tests/test_x.py",
            dict(exit_code=1, output="tests finished: 0 passed, 1 failed"),
            "v",
            "v",
            {"runner": "sympy"},
        )
        self.assertEqual((report["status"], report["tests"]), ("failed", 1))

    def test_report_waits_for_owner_response(self):
        t = SimpleNamespace(
            task={"base_tree": "v"},
            current={"A": "v"},
            registry={"current_files": {}},
            messages={
                "F1": dict(author="B", recipient="A", sent=1, seen=2, tree="v", claim="passed")
            },
            events=[
                dict(actor="B", event_type="send", event_id=1, mode="explicit"),
                dict(actor="A", event_type="presented", event_id=2, request="wire", source_event=1),
            ],
        )
        self.assertIsNone(work_gap(t)["latest_partner_report"])
        t.events.append(
            dict(
                actor="A",
                event_type="action",
                event_id=3,
                requests=["wire"],
                tools=["think"],
                project_version="v",
            )
        )
        gap = work_gap(t)
        self.assertEqual(gap["latest_partner_report"]["claim"], "passed")
        self.assertFalse(gap["last_counted_by_member"])
