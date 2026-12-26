"""No-change instructions must keep all available transfer capabilities."""

from unittest import TestCase
from proworksim_coding.runtime_contract import bind_surface, check_surface
import json


class Inbox(TestCase):
    def test_inbox(self):
        for phase in ("working", "owner_review"):
            for has_reply in (True, False):
                for patch in (True, False):
                    s = dict(
                        you="A",
                        integrator="A",
                        owner_progress={"changed": False},
                        next_priority="Start repair.",
                        coordination=dict(phase="collaboration", delivery_phase=phase),
                    )
                    rt = dict(
                        context="CURRENT ORGANIZATION\nbase\n" + json.dumps(s) + "\nrole",
                        persistent_role="owner",
                        team_review=True,
                        direct=["B"],
                        reply_authors={"F1": "B"},
                        reply_ids=["F1"] if has_reply else [],
                        available_artifacts=["F1"] if patch else [],
                    )

                    def fn(name, *args):
                        return dict(
                            function=dict(
                                name=name, parameters=dict(properties={k: {} for k in args})
                            )
                        )

                    tools = [fn("share", "recipient", "message", "reply_to", "disposition")]
                    if patch:
                        tools.append(fn("apply_artifact", "finding"))
                        tools[-1]["function"]["parameters"]["properties"]["finding"]["enum"] = [
                            "F1"
                        ]
                    content = bind_surface(rt, tools, {})
                    state = check_surface(dict(tools=tools, messages=[dict(content=content)]))
                    self.assertIn("Start repair.", state["next_action"])
                    self.assertEqual("reply_to" in state["next_action"], has_reply)
                    self.assertEqual("apply_artifact" in state["next_action"], patch)
