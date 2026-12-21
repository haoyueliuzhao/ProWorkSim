"""Owner reminders must not suppress instructions for tools on the same request."""

from copy import deepcopy
import json
from unittest import TestCase

from proworksim_coding.runtime_contract import bind_surface, check_surface


class Closeout(TestCase):
    def test_capability_combinations(self):
        for phase in ("working", "owner_review", "last_opportunity"):
            for reply, attachment in ((False, False), (True, False), (False, True), (True, True)):
                with self.subTest(phase=phase, reply=reply, attachment=attachment):
                    state = dict(
                        you="A",
                        integrator="A",
                        coordination=dict(phase="collaboration", delivery_phase=phase),
                    )

                    def fn(name, props):
                        return dict(
                            function=dict(
                                name=name, parameters=dict(properties=props, required=["message"])
                            )
                        )

                    tools = [fn("finish", {"message": {}, "summary": {}})]
                    if reply:
                        tools.append(
                            fn("share", dict(recipient={}, message={}, reply_to={}, disposition={}))
                        )
                    if attachment:
                        tools.append(fn("apply_artifact", dict(finding=dict(enum=["F2"]))))
                    route = dict(
                        direct=["B"] if reply else [],
                        reply_authors={"F1": "B"} if reply else {},
                        reply_ids=["F1"],
                        available_artifacts=["F2"] if attachment else [],
                        context="CURRENT ORGANIZATION\ncommon\n" + json.dumps(state) + "\nguide",
                    )
                    content = bind_surface(route, tools, None)
                    wire = dict(tools=tools, messages=[dict(content=content)])
                    actual = check_surface(wire)
                    self.assertEqual("reply_to" in actual["next_action"], reply)
                    self.assertEqual("apply_artifact" in actual["next_action"], attachment)
                    if phase != "working":
                        self.assertIn("finish", content.split("\n", 3)[-1])
                    if reply or attachment:
                        drift = deepcopy(wire)
                        drift["messages"][0]["content"] = content.replace(
                            actual["next_action"], "Finish now"
                        )
                        with self.assertRaisesRegex(ValueError, "capability drift"):
                            check_surface(drift)
