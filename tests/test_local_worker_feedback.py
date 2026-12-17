"""Cross-interface regressions for the native S and managed team comparison."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from jsonschema import Draft202012Validator

from proworksim import software_worker_feedback as feedback
from proworksim.format_diagnostics import schema_diagnostic

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import native_single
import observe_local_v332 as observe
import report_local_v318 as report


class Feedback(TestCase):
    def test_read_is_bounded_and_continuation_is_for_same_source(self):
        args = dict(path="x.py", patch_id="p", max_lines=500, start_line=7)
        self.assertEqual(feedback.page_request(args)["max_lines"], 180)
        self.assertEqual(args["max_lines"], 500)
        cont = feedback.page_notice(args, dict(next_cursor="offset"))["continue_read"]
        self.assertEqual(
            cont["arguments"], dict(path="x.py", patch_id="p", max_lines=500, cursor="offset")
        )
        for value in (0, False, -1, "500", None):
            self.assertEqual(feedback.page_request({"max_lines": value})["max_lines"], value)
        self.assertNotIn("continue_read", feedback.page_notice(args, dict(next_cursor=None)))

    def test_schema_and_limit_feedback(self):
        field = dict(type="integer", minimum=1, maximum=180)
        original = [dict(name="read_file", parameters=dict(properties=dict(max_lines=field)))]
        schema = feedback.read_schema(original)[0]["parameters"]
        v = Draft202012Validator(schema)
        self.assertTrue(v.is_valid({"max_lines": 500}))
        self.assertFalse(v.is_valid({"max_lines": "500"}))
        issue = schema_diagnostic(next(v.iter_errors({"max_lines": -55})))
        self.assertEqual((issue["constraint"], issue["limit"]), ("minimum", 1))
        self.assertNotIn("-55", str(issue))
        self.assertEqual(field["maximum"], 180)

    def test_invalid_target_suggestions_obey_current_manifest(self):
        entry = dict(
            argv=["python", "-m", "pytest"],
            cwd="/testbed",
            hidden_material_used=False,
            timeout_seconds=20,
        )
        paths = ["tests/test_export.py", "tests/test_export_csv.py", "tests/test_random.py"]
        tree = dict(
            files=dict.fromkeys(paths, ""), entry_metadata={p: dict(kind="file") for p in paths}
        )
        tree["entry_metadata"][paths[1]]["kind"] = "symlink"
        pick = dict(kind="pytest", targets=["tests/test_export_missing.py"])
        self.assertEqual(
            feedback.target_candidates(entry, tree, pick, []),
            [dict(kind="pytest", targets=[paths[0]])],
        )
        self.assertEqual(
            feedback.target_candidates(entry, tree, dict(targets=["missing.py"]), []), []
        )

    def test_incomplete_report_highlights_named_failure_without_changing_verdict(self):
        text = "FAIL: test_bad (export.tests.Check)\nAssertionError: mismatch\n"
        report = dict(body=text, report_id="abc", pages=[dict(start=0, end=len(text), cursor="p2")])
        pub = dict(execution=dict(stdout=text), test_evidence=dict(error="partial stream"))
        item = dict(
            execution_status="FAILED", executed_case_count=0, diagnostic=dict(state="SETUP_ERROR")
        )
        feedback.annotate(item, pub, ["export.py"], report)
        self.assertEqual(item["diagnostic"]["state"], "INCOMPLETE_REPORT")
        first = item["diagnostic"]["failure_hints"]["examples"][0]
        self.assertEqual(first["read_test_result"], dict(report_id="abc", cursor="p2"))
        self.assertIn("mismatch", first["detail"])
        self.assertEqual((item["execution_status"], item["executed_case_count"]), ("FAILED", 0))
        for state in ("TIMEOUT", "COLLECTION_ERROR", "ZERO_CASES", "NOT_EXECUTED"):
            item["diagnostic"] = dict(state=state)
            feedback.annotate(item, pub, ["export.py"], report)
            self.assertEqual(item["diagnostic"]["state"], state)
        self.assertIsNone(feedback.failure_view(dict(pub, passed=True), []))

    def test_failure_examples_sorted_and_bounded(self):
        text = "".join(
            f"FAILED pkg/test_{name}.py::test_one - broken\n" for name in ("x", "y", "z", "export")
        )
        hint = feedback.failure_view(dict(execution=dict(stdout=text)), ["pkg/export.py"])
        self.assertIn("test_export", hint["examples"][0]["test"])
        self.assertEqual(hint["omitted"], 1)
        self.assertIsNone(
            feedback.failure_view(dict(execution=dict(stdout=text, command_executed=False)), [])
        )

    def test_reviewer_excludes_foreign_stale_and_empty_runs(self):
        source = dict(
            source_reference=dict(version_id="v3"), files_sha256="x", entry_metadata_sha256="y"
        )
        receipt = dict(
            source, worker_id="a", test_sequence=4, executed_case_count=1, execution_status="PASSED"
        )
        ctx = dict(
            workspace=dict(version=source["source_reference"], changed_count=1, path_types=["test"])
        )
        body = dict(
            decision_context=ctx,
            organization_context=dict(member="a", final_signer="a"),
            task_context=dict(
                validation_scope=dict(behavior_status=dict(R1=dict(status="UNMAPPED")))
            ),
        )
        feedback.signing_review(
            body,
            [
                dict(receipt, files_sha256="old"),
                dict(receipt, worker_id="b"),
                dict(receipt, executed_case_count=0),
            ],
            source,
        )
        review = ctx.pop("before_submission")
        self.assertEqual(review["own_passing_runs"], 0)
        self.assertIn("Only test paths", str(review))
        feedback.signing_review(body, [receipt], source)
        review = ctx.pop("before_submission")
        self.assertEqual(review["own_passing_runs"], 1)
        self.assertIn("suite pass alone", str(review))
        body["organization_context"]["member"] = "b"
        feedback.signing_review(body, [receipt], source)
        self.assertNotIn("before_submission", ctx)


class Native(TestCase):
    def test_official_code_only_and_candidate_lock(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "issue"
            folder.mkdir()
            pred = dict(
                model_name_or_path=native_single.METHOD, instance_id="issue", model_patch="diff"
            )
            path = folder / "prediction.json"
            path.write_text(json.dumps(pred))
            status = dict(
                framework=native_single.METHOD,
                instance_id="issue",
                condition="Q-S",
                tree="v",
                termination="finished",
                patch=sha256(b"diff").hexdigest(),
            )
            grade = Mock(return_value=dict(resolved=True))
            native_single.grade(folder, status, grade)
            result = json.loads((folder / "endpoints.json").read_text())
            self.assertTrue(result["code"]["resolved"])
            self.assertIsNone(result["delivery"]["resolved"])
            path.write_text(json.dumps(dict(pred, model_patch="changed")))
            with self.assertRaises(ValueError):
                native_single.grade(folder, status, grade)
            grade.assert_called_once_with("issue", "Q-S")

    def test_aggregate_has_no_managed_delivery_for_native(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "Q-S" / "issue"
            folder.mkdir(parents=True)
            (root / "protocol.json").write_text(
                json.dumps(
                    dict(
                        single_agent=native_single.METHOD,
                        routes={"Q-S": [None, "Q"]},
                        pilot=["issue"],
                        team_tokens=5000000,
                    )
                )
            )
            (folder / "generation-status.json").write_text(
                json.dumps(dict(framework=native_single.METHOD, status="closed", logical_tokens=0))
            )
            (folder / "endpoints.json").write_text(
                json.dumps(dict(code=dict(resolved=True), delivery=dict(resolved=None)))
            )
            with patch.object(report, "ART", root), patch.object(report, "GEN", root):
                total = report.report()["groups"]["Q-S"]
            self.assertEqual((total["graded"], total["code"], total["delivery"]), (1, 1, None))
        rows = [
            dict(
                group="Q-" + arm,
                task="one",
                code=arm == "S",
                delivery=None if arm == "S" else False,
            )
            for arm in "SKID"
        ]
        self.assertEqual(observe.paired(rows, "code")["D-S"]["loss"], 1)
        self.assertIsNone(observe.paired(rows)["D-S"]["delta_pp"])
