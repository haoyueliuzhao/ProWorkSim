from types import SimpleNamespace
from unittest import TestCase
import json

from proworksim import software_coding_router as router
from proworksim import software_coding_surface as coding
from proworksim.software_coding_policy import PendingOwners


class CodingRouter(TestCase):
    def test_no_reuse_of_previous_test_even_if_source_identical(self):
        world = SimpleNamespace(
            state=dict(
                software_events=[
                    dict(kind="test", actor_id="a", source_reference="ref", sequence=1)
                ]
            )
        )
        result = dict(executed=True, source_reference="ref")
        router.post_test(world, "a", "run_tests", {}, result, 1)
        self.assertNotIn("versioned_test", result)
        self.assertEqual(result["case_status"], "MISSING_CURRENT_RECEIPT")

    def test_source_data_and_references_survive(self):
        evidence = dict(sequence=4, version="v3", text="dynamic_organization")
        obs = dict(dynamic_organization={}, actor_delivery_checklist={}, report=evidence)
        msgs = [
            dict(role="user", content=json.dumps(dict(observation=obs, role_task="goal"))),
            dict(
                role="user",
                content=json.dumps(
                    dict(
                        observation_delta=dict(
                            changed=obs, removed=["dynamic_organization", "done"], base="11"
                        )
                    )
                ),
            ),
            dict(role="tool", content=json.dumps(dict(observation=obs))),
            dict(role="user", content='Current work order {"graph_version":1}'),
        ]
        coding.clean_history(msgs, 2)
        self.assertEqual(
            json.loads(msgs[0]["content"]),
            dict(observation=dict(report=evidence), role_task="goal"),
        )
        self.assertEqual(
            json.loads(msgs[1]["content"])["observation_delta"],
            dict(changed=dict(report=evidence), removed=["done"], base="11"),
        )
        self.assertEqual(json.loads(msgs[2]["content"])["observation"], obs)
        self.assertIn("superseded", msgs[3]["content"])

    def test_rejected_or_unrelated_action_does_not_release_owner(self):
        m = PendingOwners({"p": "b"})
        g = dict(work=dict(p=dict(owner="b")), members=dict(b="live"))
        for action, ok, task in [
            ("begin_work", True, "p"),
            ("replace_file", False, "p"),
            ("send_message", True, "q"),
        ]:
            m.advance(
                g,
                "b",
                dict(
                    decision=dict(action=action, arguments=dict(task_id=task)), response=dict(ok=ok)
                ),
            )
            self.assertEqual(m.waiting, {"p": "b"})
        m.advance(g, "b", dict(decision=dict(action="replace_file"), response=dict(ok=True)))
        self.assertFalse(m.waiting)

    def test_syntax_is_advisory_only(self):
        self.assertEqual(router.parse_warnings({"x.py": "if True:"}, ["x.py"])[0]["line"], 1)
        self.assertEqual(router.parse_warnings({"x.py": "raise RuntimeError()"}, ["x.py"]), [])
