from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from proworksim import software_team_v328_3 as v
from proworksim.tool_outcomes import ToolRejection
from test_local_v328_1 import receipt


class Fixture(v.World):
    def __init__(self, rows):
        self.audit = {
            "tests": {str(r["test_sequence"]): r for r in rows},
            "public_case_journals": {},
        }
        self.current = receipt(99, "a", "v2", "changed")
        self.state = {
            "software_events": [
                dict(
                    kind="test",
                    actor_id=r["worker_id"],
                    sequence=r["test_sequence"],
                    executed=True,
                    passed=r["execution_status"] == "PASSED",
                    **{
                        k: r[k]
                        for k in ("source_reference", "files_sha256", "entry_metadata_sha256")
                    },
                )
                for r in rows
            ]
        }

    def audit_state(self):
        return self.audit

    def _test_paths(self, actor, event):
        return ["tests/test_f.py"]

    def org_current_identity(self, actor):
        return self.current


def empty(n=1):
    r = receipt(n, "a", "v2", "changed")
    r.update(
        executed_case_count=0,
        diagnostic={"state": "ZERO_CASES"},
        observed={"returncode": 5, "counts": {"tests_run": 0}},
    )
    return r


class TestReceiptBoundary(TestCase):
    def test_dispatch_checks_identity_and_executed_cases(self):
        rows = [
            receipt(1, "b", "v2", "changed", True),
            receipt(2, "a", "v1", "changed", True),
            dict(receipt(3, "a", "v2", "changed", True), entry_metadata_sha256="old"),
            empty(4),
            receipt(5, "a", "v2", "changed"),
        ]
        w = Fixture(rows)
        for n in (1, 2, 3, 4, True, 9):
            with self.subTest(seq=n), self.assertRaises(ToolRejection) as exc:
                w._check_arguments("a", dict(test_sequence=n))
            self.assertEqual(exc.exception.rejection["context"]["available_sequences"], [5])
        # A valid failure may be documented but cannot count as a pass.
        self.assertEqual(
            w._check_arguments("a", {}), dict(test_sequence=5, check_path="tests/test_f.py")
        )
        with self.assertRaises(ToolRejection):
            w._check_arguments("a", dict(test_sequence=5, check_path="unseen.py"))

    def test_zero_case_is_neither_a_pass_nor_an_outstanding_failure(self):
        prior = receipt(1, "a", "v2", "changed", True)
        for outcome in ("FAILED", "PASSED"):
            row = dict(empty(2), execution_status=outcome)
            w = Fixture([prior, row])
            journal = {"failed": {"@selection/x": {}}, "passed": ["@selection/x"]}
            w.audit["public_case_journals"]["2"] = journal
            with patch.object(v.old.World, "test_receipt", return_value=row):
                item = w.test_receipt({})
            self.assertEqual(item["execution_status"], "ZERO_CASES")
            self.assertEqual(journal, {"failed": {}, "passed": []})
            self.assertEqual(w._latest_same_version_test("a", prior)["sequence"], 1)
            self.assertEqual(item["observed"]["returncode"], 5)

    def test_collection_exception_is_preserved(self):
        r = empty()
        r["observed"]["counts"]["errors"] = 1
        r["diagnostic"]["state"] = "COLLECTION_ERROR"
        w = Fixture([r])
        with patch.object(v.old.World, "test_receipt", return_value=r):
            self.assertEqual(w.test_receipt({})["execution_status"], "FAILED")
        self.assertFalse(v.source_check(r))
        self.assertFalse(v.zero_cases(r))

    def test_both_tools_exclude_wrong_owner_version_and_metadata(self):
        rows = [
            receipt(1, "a", "v2", "changed", True),
            receipt(2, "a", "v1", "changed", True),
            receipt(3, "b", "v2", "changed", True),
            receipt(4, "a", "v2", "changed"),
            empty(5),
            receipt(6, "a", "v2", "other", True),
        ]
        ctx = {
            "workspace": {"version": rows[0]["source_reference"]},
            "optional_closure": {},
            "verification_review": {
                "registration": {"own": [{"test_sequence": n} for n in range(1, 7)]}
            },
        }
        body = {"organization_context": {"member": "a"}, "decision_context": ctx}
        view = {
            "tools": [
                {
                    "function": {
                        "name": k,
                        "parameters": {
                            "properties": {"test_sequence": {"enum": list(range(1, 7))}}
                        },
                    }
                }
                for k in ("record_public_check", "complete_evidence")
            ]
        }
        v.evidence_tools(view, body, rows, rows[0])
        self.assertEqual(
            [
                t["function"]["parameters"]["properties"]["test_sequence"]["enum"]
                for t in view["tools"]
            ],
            [[1, 4], [1]],
        )
        self.assertEqual(ctx["verification_review"]["registration"]["total"], 2)

    def test_repeat_retains_partial_outcomes_and_proven_regression(self):
        rows = [receipt(i, "a", "v2", "changed", i == 3) for i in (1, 2, 3)]
        rows[0]["observed"]["counts"]["failed"] = 2
        j = {
            "1": {"failed": {"a": {}, "b": {}}},
            "2": {"failed": {"b": {}}},
            "3": {"passed": ["b"]},
        }
        item = v.evidence(rows, j, "a", rows[-1])
        self.assertEqual([(r["sequence"], r["failures"]) for r in item["risks"]], [(1, 1)])
        self.assertTrue(item["current_tested"])
        with patch.object(v.old, "comparison", side_effect=[{"pass_to_failure": 1}, None]):
            risks = v.evidence(rows[:2], j, "a", rows[-1])["risks"]
        self.assertEqual(risks[0]["sequence"], 1)
        self.assertEqual(risks[0]["contrast"]["pass_to_failure"], 1)

    def test_package_fields_and_patch_filter(self):
        alias = {"type": "string", "description": "Optional patch ID"}
        tools = [
            dict(
                function=dict(
                    name=k,
                    parameters=dict(
                        required=["task_id"],
                        properties={
                            "task_id": alias,
                            **({"patch_id": alias} if k == "complete_work" else {}),
                        },
                    ),
                )
            )
            for k in ("begin_work", "complete_work")
        ]
        w = Fixture([])
        patch_data = dict(w.current, author="a", task_snapshots={"job": {"revision": 2}})
        patches = {
            "bound": patch_data,
            "unbound": dict(patch_data, task_snapshots={}),
            "other": dict(patch_data, author="b"),
            "stale": dict(patch_data, task_snapshots={"job": {"revision": 1}}),
        }
        w._software = lambda: dict(patches=patches)
        w._artifact_current = lambda p: True
        w._task = lambda t: dict(owner="a", revision=2)
        bound = v.bound_patches(w, "a", w.current)
        self.assertEqual(bound, {"job": ["bound"]})
        body = dict(
            organization_context=dict(member="a"),
            decision_context=dict(workspace=dict(version=w.current["source_reference"])),
        )
        for selected in (bound, {}):
            view = {"tools": deepcopy(tools)}
            v.evidence_tools(view, body, [], bound=selected)
            for item in view["tools"]:
                props = item["function"]["parameters"]["properties"]
                self.assertIn("Required work package", props["task_id"]["description"])
                self.assertNotIn("enum", props["task_id"])
            self.assertEqual(props.get("patch_id", {}).get("enum"), selected.get("job"))
