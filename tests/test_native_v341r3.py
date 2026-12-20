from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from proworksim_coding.coordination import fixed
from proworksim_coding.coordination_window import Window
from proworksim_coding.evidence import PYTHON, check_result, public_entry, share_status
from proworksim_coding.temporal import Timeline
from proworksim_coding.worker import local_materials


def run_check(cmd, text, code=0, runner="pytest", after="new"):
    return check_result(cmd, dict(output=text, exit_code=code), "new", after, dict(runner=runner))


class Evidence(TestCase):
    def test_only_pinned_launcher(self):
        row = dict(instance_id="i", actor_head="h", actor_image="img", base_tree="base")
        identity = dict(actor_head="h", actor_image_id="img", actor_tree="base")
        src = dict(
            admitted=True,
            instance_id="i",
            cwd="/testbed",
            source="public_repository",
            source_identity=identity,
            argv=[PYTHON, "-m", "pytest"],
            targets=["secret"],
        )
        self.assertNotIn("secret", str(public_entry(row, src)))
        for changed in [
            dict(instance_id="other"),
            dict(argv=src["argv"] + ["secret"]),
            dict(source_identity=dict(identity, actor_tree="changed")),
            dict(admitted=False),
        ]:
            self.assertIsNone(public_entry(row, dict(src, **changed)))

    def test_django_case_counts(self):
        cmd = "cd /testbed && python tests/runtests.py label"
        for name, code, state in [
            ("OK", 0, "passed"),
            ("OK (skipped=32)", 0, "no_cases"),
            ("FAILED (errors=5)", 1, "failed"),
            ("OK", None, "unconfirmed"),
        ]:
            r = run_check(cmd, "Ran 32 tests in 0.9s\n\n" + name, code, "django")
            self.assertEqual(r["status"], state)
            if code == 1:
                self.assertEqual(r["errors"], 5)

    def test_require_summary_exit_and_stable_tree(self):
        text = "=== 1 passed in 1.0s ==="
        for cmd in (
            "pytest --co",
            "pytest --collect-only",
            "pytest | tail",
            "pytest || true",
            "echo pytest",
            "pytest; true",
        ):
            self.assertNotEqual((run_check(cmd, text) or {}).get("status"), "passed")
        self.assertEqual(run_check("pytest", text, after="changed")["status"], "tree_changed")
        self.assertEqual(run_check("pytest", "no tests ran", 5)["status"], "no_cases")
        self.assertEqual(run_check("pytest", "1 error in 1s", 2)["status"], "runner_error")
        self.assertEqual(
            run_check("python bin/test a", "tests finished: 13 passed, in 1.1s", runner="sympy")[
                "tests"
            ],
            13,
        )

    def test_caught_error_is_not_pass_or_verified_failure(self):
        cmd = "python - <<'EOF'\nexcept ValueError: pass\nEOF"
        self.assertEqual(run_check(cmd, cmd + "\nok")["status"], "unconfirmed_probe")
        observed = run_check(cmd, cmd + "\nUnboundLocalError")
        self.assertEqual(observed["status"], "possible_error")
        self.assertEqual(share_status(dict(tree="new"), [observed])["basis"], "no_confirmed_cases")

    def test_patch_materials(self):
        with TemporaryDirectory() as folder:
            p = Path(folder)
            digest = sha256(b"diff").hexdigest()
            file = p / (digest + ".patch")
            data = {"F1": dict(author="A", tree="new", digest=digest)}
            file.write_bytes(b"diff")
            ref = local_materials(p, data, "old", None)["received_patches"]["F1"]
            self.assertEqual(ref["file"], str(file))
            self.assertFalse(ref["matches_checkout"])
            file.write_bytes(b"wrong")
            self.assertIsNone(
                local_materials(p, data, "new", None)["received_patches"]["F1"]["file"]
            )

    def test_failure_retention_by_command_and_tree(self):
        failed = run_check("pytest a", "1 failed in 1s", 1)
        ok = run_check("pytest b", "1 passed in 1s")
        checks = [failed, ok]
        self.assertEqual(share_status(dict(tree="new"), checks)["basis"], "failures_observed")
        self.assertEqual(share_status(dict(tree="old"), checks)["basis"], "no_confirmed_cases")
        checks.append(run_check("pytest a", "1 passed in 1s"))
        self.assertEqual(share_status(dict(tree="new"), checks)["basis"], "selected_cases_passed")

    def test_feedback_priority_bounded_and_scoped(self):
        t = Timeline(dict(base_tree="old", issue="issue", requirements=dict(R1="text")))
        t.graph(fixed(), 1)
        t.current.update(A="new", B="new")
        t.send(
            dict(
                id="F1",
                author="A",
                recipient="B",
                tree="new",
                digest="hash",
                message="review",
                sent_at=0,
            )
        )

        def check(cmd, text, code, visible):
            result = run_check(cmd, text, code)
            t.step(
                dict(
                    member="B",
                    before="new",
                    after="new",
                    actions=[dict(tool="terminal")],
                    status="paused",
                    turn_tokens=100,
                    check=result,
                    visible=visible,
                )
            )
            if code == 0:
                t.receipts("B", "new", t.last_action["B"], "verified", tests=1)

        check("pytest a", "1 failed in 1s", 1, dict(F1="call"))
        Window().prioritize(t, 10)
        self.assertFalse(t.queue)
        w = Window()
        w.prioritize(t, 50000)
        self.assertEqual(t.queue, ["B", "A"])
        self.assertEqual(w.context(t, "B", 50000)["priority"]["finding"], "F1")
        t.queue.clear()
        w.prioritize(t, 50000)
        self.assertFalse(t.queue)
        check("pytest b", "1 passed in 1s", 0, {})
        self.assertEqual(t.work[t.package["B"]]["status"], "check_failed")
        t.current["A"] = "later"
        self.assertFalse(w.context(t, "A", 50000)["candidate_checks"])
        self.assertNotIn("priority", w.context(t, "B", 50000))
