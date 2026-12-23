import unittest
from types import SimpleNamespace
from jsonschema import Draft7Validator
from proworksim_coding.owner_feedback import reactions, comparison
from proworksim_coding.public_checks import public_arguments, public_schema
from proworksim_coding.partner_policy import ready_signals, menu, wire
from proworksim_coding.graph_window import initialize
from test_native_v3562 import timeline


class Feedback(unittest.TestCase):
    def setUp(self):
        self.t = t = timeline()
        t.task.update(sfd="D", owner_feedback=True, panel3562="A1", issue="public issue", arm="K")
        initialize(t, None, "K")
        self.w = SimpleNamespace()

    def test_response_and_repeated_context(self):
        t = self.t
        t.messages["F1"] = dict(
            tree="base", patch=False, author="B", recipient="A", claim="new", seen=None
        )
        i = t.emit("send", "B", "A", mode="explicit", finding="F1")
        self.assertFalse(ready_signals(self.w, t))
        t.emit("action", "A", requests=["old"], tools=["terminal"])
        t.emit("presented", "A", "F1", source=i, request="later")
        self.assertFalse(ready_signals(self.w, t))
        j = t.emit("action", "A", requests=["later"], tools=["file_editor"])
        hand = ready_signals(self.w, t)
        self.assertEqual(next(iter(hand.values()))["owner_response"]["action"], j)
        self.w.processed_public_results = set(hand)
        self.assertFalse(ready_signals(self.w, t))

    def test_review_logged_after_action(self):
        t = self.t
        i = t.emit(
            "artifact_review",
            "B",
            "F1",
            status="passed",
            result=dict(
                tests=3, target="x", status="passed", reference=dict(status="passed", tests=3)
            ),
        )
        j = t.emit("action", "A", requests=["r"], tools=["think"])
        t.emit("review_presented", "A", "F1", request="r", source=i)
        self.assertEqual(reactions(t.events)[i]["action"], j)
        import json

        row = json.loads(
            wire(t, list(ready_signals(self.w, t).values()), 4000000)["messages"][1]["content"]
        )["results"][0]
        self.assertFalse(row["version_outcomes_differ"])
        self.assertIsNone(comparison(dict(status="passed", tests=3))["version_outcomes_differ"])

    def test_candidate(self):
        t = self.t
        t.current["A"] = "changed"
        i = t.emit("send", "A", "B", mode="checkpoint", finding="F1")
        t.messages["F1"] = dict(tree="changed", patch=True, author="A", recipient="B", sent=i)
        t.registry["current_files"]["A"] = {
            "tests/test_x.py": "a",
            "test_probe/project/__init__.py": "b",
        }
        t.registry["additions"] = {"A": ["test_probe/project/__init__.py"]}
        self.assertFalse(ready_signals(self.w, t))
        t.registry["current_files"]["A"]["pkg/core.py"] = "new"
        self.assertIn(
            "candidate", menu(t)[1]["function"]["parameters"]["properties"]["gap"]["enum"]
        )
        batch = ready_signals(self.w, t)
        self.assertEqual(list(batch), [("first_published_source",)])
        self.w.processed_public_results = set(batch)
        self.assertFalse(ready_signals(self.w, t))
        t.current["A"] = "next"
        self.assertNotIn(
            "candidate", menu(t)[1]["function"]["parameters"]["properties"]["gap"]["enum"]
        )

    def test_public_contract(self):
        fn = dict(
            parameters=dict(
                type="object",
                properties=dict(
                    mode=dict(type="string", enum=["compare", "run", "find"]),
                    target=dict(type="string"),
                    finding=dict(type="string", enum=["F1"]),
                ),
            ),
            description="public",
        )
        public_schema(fn)
        params = fn["parameters"]
        validator = Draft7Validator(params)
        base = dict(mode="compare", target="test_core.py")
        for variant in [
            dict(timeout=60),
            dict(timeout="60"),
            dict(timeout=91),
            dict(timeout=True),
            dict(command="test"),
            dict(finding="F1", mode="run"),
            dict(finding="F2"),
            dict(target=" "),
            dict(find=True),
            dict(finding="F1"),
        ]:
            x = base | variant
            self.assertEqual(validator.is_valid(x), public_arguments(params, x) is None)
        self.assertIsNone(public_arguments(params, base | dict(timeout="60")))
        self.assertFalse(public_arguments(params, dict(mode="run", command="false"))["executed"])
