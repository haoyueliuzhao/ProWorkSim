from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from proworksim import software_team_v328_3 as v
from test_local_v328_1 import receipt
from unittest.mock import patch
import json


class Evidence(TestCase):
    def setUp(self):
        self.t = receipt(2, "a", "v2", "new")
        self.t.update(
            baseline_comparison=dict(
                status="compared",
                baseline_stdout="stdout",
                comparison_id="id",
                baseline_tree="original",
                candidate_tree="new",
                selection=self.t["selection"],
                changed_test_files=[],
                source="isolated_original_tree",
            ),
            public_failure_summary={"counts": {"also_on_baseline": 1}},
        )
        self.j = {
            "2": {
                "failed": {"failure": {"sequence": 2, "classification": "also_on_baseline"}},
                "passed": ["ok"],
            }
        }

    def test_auto_control_does_not_create_a_pass(self):
        item = v.evidence([self.t], self.j, "a", self.t)
        self.assertFalse(item["risks"])
        self.assertEqual(item["contrasts"][2]["also_on_baseline"], 1)
        self.assertEqual(self.t["execution_status"], "FAILED")

    def test_incomplete_or_wrong_reference_retains_warning(self):
        for delta in (
            dict(status="reference_unavailable"),
            dict(baseline_stdout=None),
            dict(changed_test_files=["x"]),
            dict(selection={}),
            dict(candidate_tree="different"),
            dict(baseline_tree="new"),
            dict(source="other"),
        ):
            other = dict(self.t, baseline_comparison=dict(self.t["baseline_comparison"], **delta))
            self.assertTrue(v.evidence([other], self.j, "a", other)["risks"])
        self.t["observed"]["counts"]["errors"] = 2
        self.assertTrue(v.evidence([self.t], self.j, "a", self.t)["risks"])

    def test_error_only_without_nodes(self):
        self.t["observed"]["counts"] = {"errors": 3}
        self.t["executed_case_count"] = 0
        r = v.evidence([self.t], {}, "a", self.t)
        self.assertFalse(r["current_tested"])
        self.assertEqual(r["risks"][0]["failures"], 3)

    def test_repeated_selection_is_not_a_replacement(self):
        second = receipt(3, "a", "v2", "new")
        third = receipt(4, "a", "v2", "new", True)
        self.j.update({"3": {"failed": {"other": {}}}, "4": {"passed": ["other"]}})
        self.t.pop("baseline_comparison")
        r = v.evidence([self.t, second, third], self.j, "a", third)
        self.assertEqual([x["sequence"] for x in r["risks"]], [2])
        self.j["4"]["passed"].append("failure")
        self.assertFalse(v.evidence([self.t, second, third], self.j, "a", third)["risks"])

    def test_mixed_control_and_stale_claim(self):
        self.j["2"]["failed"]["other"] = dict(sequence=2, classification="regression")
        self.t["observed"]["counts"]["failed"] = 2
        self.t["public_failure_summary"]["counts"]["regression"] = 1
        r = v.evidence([self.t], self.j, "a", dict(self.t, files_sha256="later"))
        self.assertEqual(r["risks"][0]["relation"], "EARLIER_FAILURE_RECHECK")
        self.assertEqual(r["contrasts"][2]["pass_to_failure"], 1)
        self.assertFalse(r["current_tested"])

    def test_narrow_success_does_not_upgrade_claim(self):
        body = {
            "organization_context": {"member": "a", "assignments": []},
            "task_context": {
                "validation_scope": {
                    "behavior_status": {"x": {"status": "CANDIDATE_CHECKED"}},
                    "exact_version_checks": [],
                }
            },
            "decision_context": {
                "verification_review": {"current_failures": [{"cases": 0, "sequence": 1}]},
                "workspace": {"changed_count": 1},
            },
        }
        v.present(body, v.evidence([], {}, "a", self.t), [])
        self.assertFalse(body["decision_context"]["verification_review"]["current_failures"])
        self.assertEqual(
            body["task_context"]["validation_scope"]["behavior_status"]["x"]["status"],
            "TEST_RAN_BEHAVIOR_UNVERIFIED",
        )


class Responsibility(TestCase):
    def setUp(self):
        self.work = dict(owner="a", reviewer="b", scope=["R1"], authors=[])
        self.source = dict(object_id="a", version_id="v2")
        self.state = dict(
            project_graph={"structural_facts": {"owner_versions": {"t": self.source}}},
            organization_graph=dict(work={"t": self.work}, members={"a": "live", "b": "live"}),
            execution_access={
                "a": dict(workspace_tree="new", workspace="a/v2"),
                "b": dict(workspace_tree="new", workspace="b/v3", native_tools=["run_tests"]),
            },
        )
        self.previous = {
            "t": dict(
                reviewer="b",
                recipient="a",
                target="a/v1",
                own_source="b/v1",
                route="same_tree",
                patch=None,
            )
        }
        self.b = self.state["execution_access"]["b"]

    def follow(self, tests=()):
        return v.followups(self.state, self.previous, tests)

    def test_version_refresh_without_grant_transfer(self):
        old = deepcopy(self.previous)
        row = self.follow([receipt(2, "b", "v1", "original", True)])[0]
        self.assertTrue(row["renewed"])
        self.assertEqual((row["status"], row["target"], row["checks"]), ("assigned", "a/v2", []))
        self.assertEqual(self.previous, old)
        self.b["workspace_tree"] = "other"
        self.assertEqual(self.follow()[0]["status"], "needs_access")

    def test_own_published_fix_cannot_be_independent(self):
        self.b.update(own_patches=["p"], published_versions={"p": "b/v3"})
        self.assertEqual(self.follow()[0]["status"], "self_check_only")

    def test_match_does_not_imply_success(self):
        r = receipt(3, "b", "v3", "new")
        self.assertEqual(self.follow([r])[0]["status"], "tested_scope_only")
        self.assertFalse(self.follow([dict(r, executed_case_count=0)])[0]["checks"])
        self.assertFalse(self.follow([dict(r, tree_hash="old")])[0]["checks"])

    def test_no_authority_survives_reassignment_or_closure(self):
        self.work["reviewer"] = "c"
        self.assertFalse(self.follow())
        self.work.update(reviewer="b", completed=True)
        self.assertFalse(self.follow())
        self.work["completed"] = False
        self.state["organization_graph"]["members"]["b"] = "paused"
        self.assertEqual(self.follow()[0]["status"], "member_unavailable")

    def test_review_grant_requires_tools_and_opened_source(self):
        self.b.update(
            workspace_tree="other",
            review_patches=["p"],
            published_versions={"p": "a/v2"},
            review_grants_by_patch={"p": ["t"]},
        )
        self.assertEqual(self.follow()[0]["status"], "needs_access")
        self.b["native_tools"] += ["open_patch_review", "run_patch_review_tests"]
        self.assertEqual(self.follow()[0]["entry"], "open_patch_review")
        self.b["opened_reviews"] = ["p"]
        self.assertEqual(self.follow()[0]["entry"], "run_patch_review_tests")
        self.b["review_grants_by_patch"] = {"p": ["other"]}
        self.assertEqual(self.follow()[0]["status"], "needs_access")

    def test_confirmation_respects_budget_and_user_choice(self):
        b = dict(remaining_attempts=3, remaining_decisions=4, available_tokens=4 * v.BOUND)
        self.assertTrue(v.empty_guard(b, False))
        self.assertFalse(v.empty_guard(b, True))
        for k in b:
            self.assertFalse(v.empty_guard(dict(b, **{k: 1}), False))

    def test_review_only_on_live_work(self):
        w = SimpleNamespace(
            review_strategy=SimpleNamespace(organize=False),
            _conflicts=lambda m: [],
            control=lambda: {},
            protocol=lambda: {},
        )
        rt = SimpleNamespace(
            prepared=SimpleNamespace(world=w), progress=lambda: {"b": {"state": "published"}}
        )
        self.assertFalse(v.Runtime.should_offer_finish_review(rt, "b"))
        self.assertTrue(v.Runtime.should_offer_finish_review(rt, v.SIGNER))
        rt.progress = lambda: {"b": {"state": "unpublished"}}
        self.assertTrue(v.Runtime.should_offer_finish_review(rt, "b"))

    def test_evidence_tool_uses_only_own_current_pass(self):
        checks = [
            receipt(1, "b", "v2", "new", True),
            receipt(2, "a", "v1", "old", True),
            receipt(3, "a", "v2", "new"),
        ]
        body = {
            "organization_context": {"member": "a"},
            "decision_context": {"workspace": {"version": self.source}, "optional_closure": {}},
        }
        tool = {
            "function": {
                "name": "complete_evidence",
                "parameters": {"properties": {"test_sequence": {}}},
            }
        }
        view = dict(tools=[tool])
        v.evidence_tools(view, body, checks)
        self.assertFalse(view["tools"])
        checks.append(receipt(4, "a", "v2", "new", True))
        view["tools"] = [tool]
        v.evidence_tools(view, body, checks)
        self.assertEqual(tool["function"]["parameters"]["properties"]["test_sequence"]["enum"], [4])

    def test_osa_gets_followup_and_never_an_automatic_change(self):
        state = deepcopy(self.state)
        state["organization_graph"]["roles"] = {}
        state["organization_graph"]["work"]["t"].update(completed=False, children=[])
        agent = v.Strategy(True)
        agent.targets = self.previous
        agent.world = SimpleNamespace(audit_state=lambda: {"tests": {}})
        wire = {"messages": [{"content": "role"}, {"content": "{}"}], "tools": []}
        with patch.object(
            v.old.base.Strategy, "assess", lambda a, s, ask: ask(wire, "organization")
        ):
            result = agent.assess(state, lambda w, phase: json.loads(w["messages"][-1]["content"]))
        row = result["responsibility_review"]["verification_follow_up"][0]
        self.assertEqual(row["target"], "a/v2")
        self.assertEqual(row["status"], "assigned")
        self.assertEqual(self.previous["t"]["target"], "a/v1")
        self.assertEqual(state["organization_graph"]["work"]["t"]["owner"], "a")
        self.assertEqual(wire["messages"][-1]["content"], "{}")
