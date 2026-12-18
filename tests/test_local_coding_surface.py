from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from jsonschema import Draft202012Validator
from proworksim import software_coding_surface as coding


def tool(name, **props):
    return {
        "type": "function",
        "function": dict(
            name=name,
            description="old",
            parameters=dict(
                type="object", properties=props, required=list(props), additionalProperties=False
            ),
        ),
    }


class CodingSurface(TestCase):
    def setUp(self):
        self.state = dict(
            editable=["lead"],
            selected=None,
            downstream=[],
            reopen=[],
            evidence=False,
            peers=["b"],
            dynamic=False,
        )
        self.org = dict(member="a", final_signer="a", assignments=[])
        self.ctx = dict(workspace=dict(changed_count=0, available_count=0), verification_review={})
        self.tools = [
            tool(n, task_id=dict(type="string"))
            for n in ("begin_work", "complete_work", "complete_evidence", "reopen_work")
        ] + [
            tool(n)
            for n in (
                "abort_episode",
                "handoff_patch",
                "work_todo",
                "offer_transfer",
                "submit_integration",
                "split_work",
                "review_evidence",
                "integrate_patch",
            )
        ]
        self.tools.append(
            tool("fix_patch", task_ids=dict(type="array"), message=dict(type="string"))
        )
        self.tools.append(
            tool(
                "send_message",
                recipient=dict(enum=["a", "b", "c", coding.OSA]),
                task_id=dict(type="string"),
                body=dict(type="string"),
                organization_request=dict(type="object"),
            )
        )

    def menu(self):
        return {
            t["function"]["name"]: t["function"]["parameters"]
            for t in coding.menu(self.tools, self.org, self.ctx, self.state)
        }

    def test_no_admin_for_ordinary_edit(self):
        original = deepcopy(self.tools)
        self.assertEqual(set(self.menu()), {"submit_integration", "send_message"})
        self.assertEqual(self.tools, original)
        self.org["member"] = "b"
        self.state["peers"] = []
        self.assertEqual(self.menu(), {})
        self.ctx["workspace"].update(changed_count=1, available_count=1)
        m = self.menu()
        self.assertEqual(set(m), {"fix_patch", "integrate_patch"})
        Draft202012Validator(m["fix_patch"]).validate({"message": "share"})
        self.assertEqual(
            coding.normalize(None, "a", "fix_patch", {"message": "share"})["task_ids"], []
        )
        self.assertEqual(
            coding.normalize(None, "a", "fix_patch", {"task_ids": ["lead"]})["task_ids"], ["lead"]
        )

    def test_real_blocker_or_choice_restores_only_applicable_actions(self):
        self.state.update(
            editable=["one", "two"], downstream=["two"], reopen=["three"], evidence=True
        )
        m = self.menu()
        self.assertEqual(m["begin_work"]["properties"]["task_id"]["enum"], ["one", "two"])
        self.assertEqual(m["complete_work"]["properties"]["task_id"]["enum"], ["two"])
        self.assertEqual(m["reopen_work"]["properties"]["task_id"]["enum"], ["three"])
        self.assertIn("review_evidence", m)
        self.state.update(editable=["two"], selected="one")
        self.assertIn("begin_work", self.menu())

    def test_downstream_work_and_reassignment_follow_actual_graph(self):
        tasks = dict(
            first=dict(owner="a", depends_on=[]), other=dict(owner="b", depends_on=["first"])
        )
        work = {t: dict(children=[], completion=None) for t in tasks}
        w = SimpleNamespace(
            dynamic=lambda: dict(work=work, active_work={}),
            _task=tasks.get,
            available_workers=lambda: {"a", "b", "c"},
            _editable_packages=lambda actor: ["first"],
            has_osa=True,
        )
        rt = SimpleNamespace(stopped={"c"}, work_ended=set())
        state = coding.state(w, "a", rt)
        self.assertEqual(state["downstream"], ["first"])
        self.assertEqual(state["peers"], ["b"])
        work["first"]["completion"] = dict(kind="code")
        state = coding.state(w, "a", rt)
        self.assertEqual(state["reopen"], ["first"])
        self.assertEqual(state["downstream"], [])
        tasks["first"]["owner"] = "b"
        self.assertEqual(coding.state(w, "a", rt)["reopen"], [])

    def test_fixed_no_controller_dynamic_requires_real_request(self):
        fixed = Draft202012Validator(self.menu()["send_message"])
        fixed.validate(dict(recipient="b", body="finding"))
        for peer in ("a", "c", coding.OSA):
            self.assertFalse(fixed.is_valid(dict(recipient=peer, body="finding")))
        self.assertNotIn(coding.REQUEST, self.menu())
        self.state["dynamic"] = True
        dynamic = Draft202012Validator(self.menu()["send_message"])
        req = dict(recipient=coding.OSA, task_id="lead", organization_request={})
        self.assertFalse(dynamic.is_valid(req))
        report = Draft202012Validator(self.menu()[coding.REQUEST])
        report.validate(dict(blocker="Unable to proceed"))
        self.assertFalse(report.is_valid({}))
        self.assertFalse(dynamic.is_valid(dict(recipient=coding.OSA, body="finding")))
        self.assertFalse(dynamic.is_valid(dict(req, recipient="b", body="finding")))

    def test_peer_default_never_guesses_between_multiple_packages(self):
        note = dict(recipient="b", body="claim")
        with patch.object(coding, "routes", return_value={"b": ["x"]}):
            self.assertEqual(coding.normalize(None, "a", "send_message", note)["task_id"], "x")
        with patch.object(coding, "routes", return_value={"b": ["x", "y"]}):
            self.assertEqual(
                coding.normalize(None, "a", "send_message", note)["task_id"], "root_goal"
            )
            exact = dict(note, task_id="missing")
            self.assertIs(coding.normalize(None, "a", "send_message", exact), exact)
        self.assertNotIn("task_id", note)

    def test_public_issue_and_messages_survive_projection(self):
        issue = "User says complete_work and abort_episode.\nDo not strip this."
        packet = dict(
            role_task=issue,
            observation=dict(
                contract=issue,
                delivery_readiness={"old": True},
                messages=[{"body": issue}],
                workspace_reference=dict(version_id="v4"),
                initial_public_feedback="broken",
            ),
            current_file_authority=dict(owned={"p": ["a.py"]}, action="obsolete"),
        )
        coding.simplify_snapshot(packet, True, False)
        self.assertNotIn("delivery_readiness", packet["observation"])
        self.assertEqual(packet["role_task"], issue)
        self.assertEqual(packet["observation"]["messages"], [{"body": issue}])
        self.assertEqual(packet["current_file_authority"], dict(owned={"p": ["a.py"]}))
        self.assertEqual(packet["observation"]["initial_public_feedback"], "broken")
        delta = dict(
            observation_delta=dict(
                changed=dict(
                    organization_protocol={"hidden": True},
                    messages=[dict(same_message_at=[0, "messages", 0])],
                ),
                removed=["member_registry", "patches"],
                inherits_observation_at_message=0,
            )
        )
        coding.simplify_snapshot(delta, True, False)
        self.assertEqual(delta["observation_delta"]["removed"], ["patches"])
        self.assertEqual(
            delta["observation_delta"]["changed"],
            dict(messages=[dict(same_message_at=[0, "messages", 0])]),
        )

    def test_status_cannot_restore_old_approval_rules(self):
        internal = dict(
            organization_context={"version": 4},
            your_closure="must finish paperwork",
            candidates=[dict(patch_id="patch-1", author="b", decision="legacy review")],
        )
        status = coding.status_view(internal, dict(view="organization"))
        self.assertEqual(status["candidates"], [dict(patch_id="patch-1", author="b")])
        self.assertNotIn("your_closure", status)
        self.assertIn("your_closure", internal)
        package = {"ready": False, "gaps": [{"kind": "upstream_not_current"}]}
        self.assertEqual(coding.status_view(package, dict(view="package")), package)
