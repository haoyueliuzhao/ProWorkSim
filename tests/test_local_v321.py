"""Local control tests for the v321 response and execution rules."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from proworksim import software_team_v321 as team
from grade_evidence_v321 import evidence


class Repairs(TestCase):
    def test_hazards(self):
        self.assertTrue(team.hazards("a.py", "ok=1\n", "bad=(\n"))
        self.assertFalse(team.hazards("a.py", "ok=1\n", "ok=3\n"))
        self.assertFalse(team.hazards("a.py", "bad=(\n", "bad2=(\n"))
        self.assertTrue(team.hazards("a.txt", "abc\n" * 100, "abc\n" * 10))
        self.assertTrue(team.hazards("a.txt", "normal", "AA-page boundary", ["page boundary"]))

    def test_confirm_bound(self):
        args = ["member_001", "v1", "sample.py", "old", "replacement"]
        for i in range(len(args)):
            changed = args.copy()
            changed[i] += "x"
            self.assertNotEqual(team.token(*args), team.token(*changed))

    def test_no_legacy_instruction(self):
        row = dict(
            observation_delta=dict(
                changed=dict(
                    delivery_readiness=dict(
                        final_steps_after_package_chain=["fix_patch"], final_test=13
                    )
                )
            ),
            text="fix_patch",
        )
        team.clean_fields(row)
        self.assertEqual(
            row,
            dict(
                observation_delta=dict(changed=dict(delivery_readiness=dict(final_test=13))),
                text="fix_patch",
            ),
        )

    def test_grading(self):
        with TemporaryDirectory() as root:
            f = Path(root)
            patch = b"diff --git a/code.py b/code.py\n--- a/code.py\n+++ b/code.py\n@@ -1 +1 @@\n-a=1\n+a=(\n"
            (f / "patch.diff").write_bytes(patch)
            raw = {
                "resolved": False,
                "patch_exists": True,
                "patch_successfully_applied": False,
                "infra_failure": False,
            }
            (f / "report.json").write_text(json.dumps({"t": raw}))
            (f / "run_instance.log").write_text("Applied patch code.py cleanly.")
            text = '>>>>> Start Test Output\n  File "/testbed/code.py", line 1\n    a=(\n      ^\nSyntaxError: unexpected EOF\n>>>>> End Test Output\n>>>>> Test Exit Code: 1\n'
            (f / "test_output.txt").write_text(text)
            self.assertEqual(evidence(f, "t", patch)["reason"], "candidate_import_failure")
            self.assertIsNone(evidence(f, "t", patch + b"\n"))
            for change in (
                text.replace("line 1", "line 2"),
                text.replace("code.py", "lib.py"),
                text.replace("SyntaxError", "ModuleNotFoundError"),
            ):
                (f / "test_output.txt").write_text(change)
                self.assertIsNone(evidence(f, "t", patch))
            (f / "test_output.txt").write_text(text)
            (f / "report.json").write_text(json.dumps({"t": dict(raw, infra_failure=True)}))
            self.assertIsNone(evidence(f, "t", patch))

    def test_queue(self):
        from unittest.mock import patch
        import batch_local_v318 as batch

        with TemporaryDirectory() as tmp:
            p = dict(
                pilot=["a", "b"],
                stages=[["G-G"], ["G-Q"]],
                routes={"G-G": ["G", "G"], "G-Q": ["G", "Q"]},
            )
            completed = []

            def grade(i, a):
                completed.append((i, a))
                return "score_unknown" if (i, a) == ("a", "G-G") else "graded"

            with patch.multiple(
                batch,
                P=p,
                GEN=Path(tmp),
                PAUSE=Path(tmp) / "PAUSE",
                VERSION="v321",
                generate=lambda i, a: "closed",
                grade=grade,
            ):
                batch.dispatch()
            self.assertEqual(len(completed), 4)
            self.assertEqual(
                json.loads((Path(tmp) / "exceptions.jsonl").read_text())["issue"], "score_unknown"
            )
