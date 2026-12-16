import json
from unittest import TestCase
from unittest.mock import patch

from proworksim import software_team_v328_1 as v
from proworksim.tool_outcomes import ToolRejection


def receipt(seq, actor, version, content, passed=False):
    return dict(
        worker_id=actor,
        test_sequence=seq,
        selection={"kind": "pytest", "targets": ["tests/test_f.py"]},
        test_command=["python", "-m", "pytest", "tests/test_f.py"],
        execution_status="PASSED" if passed else "FAILED",
        executed_case_count=2,
        observed={"counts": {"failed": int(not passed)}, "stdout_sha256": str(seq)},
        tree_hash=content,
        files_sha256=content,
        entry_metadata_sha256="meta",
        named_outcomes_digest="known",
        on_baseline_content=content == "original",
        source_reference={"object_id": actor, "version_id": version},
    )


class Review(TestCase):
    def setUp(self):
        self.baseline = receipt(1, "b", "v1", "original", True)
        self.edit = receipt(2, "a", "v2", "changed")
        self.edit["baseline_comparison"] = dict(
            status="compared",
            candidate_tree="changed",
            baseline_tree="original",
            selection=self.edit["selection"],
            baseline_stdout="1",
            changed_test_files=[],
        )
        self.j = {
            "1": {"passed": ["a", "b", "@selection/id"]},
            "2": {"passed": ["a"], "failed": {"b": {}}},
        }

    def test_peer_comparison(self):
        a = v.evidence([self.baseline, self.edit], self.j, "a", self.edit)
        self.assertEqual(a["risks"][0]["relation"], "CURRENT_FAILED")
        self.assertEqual(a["contrasts"][2]["pass_to_failure"], 1)
        self.assertEqual(a["contrasts"][2]["baseline_worker"], "b")
        self.assertFalse(v.evidence([self.edit], self.j, "b", self.baseline)["risks"])

    def test_no_unsafe_match(self):
        for delta in [
            dict(test_sequence=3),
            dict(test_command=["other"]),
            dict(selection={}),
            dict(observed={}),
            dict(on_baseline_content=False),
            dict(tree_hash="other"),
        ]:
            self.assertIsNone(v.comparison(self.edit, [dict(self.baseline, **delta)], self.j))
        self.assertIsNone(
            v.comparison(self.edit, [self.baseline], dict(self.j, **{"1": {"passed": ["a", "c"]}}))
        )
        self.edit["baseline_comparison"]["changed_test_files"] = ["tests/test_f.py"]
        self.assertIsNone(v.comparison(self.edit, [self.baseline], self.j))

    def test_return_to_old_content(self):
        again = receipt(3, "a", "v3", "changed")
        m = v.evidence([self.edit], self.j, "a", again)
        self.assertEqual(m["risks"][0]["relation"], "SAME_CONTENT_FAILED")
        self.assertFalse(m["current_tested"])
        again["entry_metadata_sha256"] = "new"
        self.assertEqual(
            v.evidence([self.edit], self.j, "a", again)["risks"][0]["relation"],
            "EARLIER_FAILURE_RECHECK",
        )

    def test_narrow_pass_does_not_resolve(self):
        candidate = receipt(3, "a", "v3", "repaired", True)
        self.j["3"] = {"passed": ["a"]}
        self.assertTrue(v.evidence([self.edit, candidate], self.j, "a", candidate)["risks"])
        self.j["3"]["passed"].append("b")
        self.assertFalse(v.evidence([self.edit, candidate], self.j, "a", candidate)["risks"])
        back = receipt(4, "a", "v4", "changed")
        self.assertEqual(
            v.evidence([self.edit, candidate], self.j, "a", back)["risks"][0]["relation"],
            "SAME_CONTENT_FAILED",
        )

    def test_diagnosis(self):
        self.edit["diagnostic"] = {"state": "UNKNOWN"}
        self.assertEqual(v.diagnosis(self.edit)["state"], "FAILED")
        self.edit["diagnostic"]["state"] = "COLLECTION_ERROR"
        self.assertEqual(v.diagnosis(self.edit)["state"], "COLLECTION_ERROR")
        self.assertEqual(v.diagnosis(self.edit)["execution"], "FAILED")

    def test_edit_advice_only(self):
        old = r"a\nb"
        self.assertIsNone(v.escape_hint("a\nb\na\nb", old))
        self.assertIsNone(v.escape_hint("a\nb\n" + old, old))

        class Fixture(v.World):
            def __init__(self):
                pass

            def _bundle(self, *args, **kwargs):
                return None, None, {}

            def _text_entry(self, *args):
                return "line\na\nb"

        reject = ToolRejection(
            "miss",
            code="replacement_not_unique",
            category="business_constraint",
            context={"exact_occurrences": 0},
        )
        with patch.object(v.base.World, "_action_replace_file", side_effect=reject) as edit:
            with self.assertRaises(ToolRejection) as ctx:
                Fixture()._action_replace_file("a", "p", "x", old, "change")
            self.assertEqual(
                ctx.exception.rejection["context"]["newline_hint"],
                dict(line=2, automatic_replacement=False),
            )
            edit.assert_called_once()

    def test_organization_signal(self):
        state = dict(
            organization_graph=dict(work={"task": {"owner": "a", "reviewer": "b"}}, roles={}),
            project_graph={"trigger": {}},
        )
        review = v.evidence([self.baseline, self.edit], self.j, "a", self.edit)
        msg = v.responsibilities(state, review)
        self.assertEqual(msg["risks"][0]["contrast"]["pass_to_failure"], 1)
        self.assertEqual(msg["duties"][0]["reviewer"], "b")
        wire = {
            "messages": [{"content": "Current"}, {"content": "{}"}],
            "tools": [{"id": "action"}],
        }
        revised = v.advise(wire, msg)
        self.assertEqual(wire["tools"], revised["tools"])
        self.assertIn("responsibility_review", json.loads(revised["messages"][-1]["content"]))
        self.assertEqual(wire["messages"][-1]["content"], "{}")
