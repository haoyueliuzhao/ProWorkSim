from copy import deepcopy
from unittest import TestCase
import json
from proworksim_coding.temporal import Timeline
from proworksim_coding.timing_policy import decision_wire, parse, alternatives, apply
from proworksim_coding.coordination import fixed
from proworksim_coding.continuation import open_team


def reply(name, **args):
    return {
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "tool_calls": [{"function": {"name": name, "arguments": json.dumps(args)}}]
                },
            }
        ]
    }


class Timing(TestCase):
    def setUp(self):
        self.t = Timeline(dict(issue="unit", base_tree="base", requirements={"R1": "public"}))
        self.t.graph(fixed(), 1)

    def test_exclusive_and_not_counting_scheduling(self):
        t = self.t
        wire = decision_wire(t, 1000000, "T1")
        choice = parse(reply("KEEP", focus="adequate", schedule="sequence_B_A"), wire)
        self.assertEqual(apply(t, alternatives(t, 1000000)[choice["schedule"]]), [])
        self.assertEqual((t.graph_version, t.queue), (1, ["B", "A"]))
        for obj in [
            reply("KEEP", focus="adequate", schedule="none", option="pause_B"),
            reply("CHANGE", focus="adequate", option="sequence_B_A"),
            reply("ABSTAIN"),
            reply("ABSTAIN", missing="verification"),
        ]:
            with self.assertRaises((ValueError, KeyError)):
                parse(obj, wire)
        obj = reply("ABSTAIN", missing="version")
        self.assertEqual(parse(obj, wire)["missing"], "version")
        obj["choices"][0]["message"]["tool_calls"] *= 2
        with self.assertRaises(ValueError):
            parse(obj, wire)

    def test_opening_one_to_four(self):
        for size in range(1, 5):

            class Script:
                remaining = 5000000

                def __call__(self, m, wire):
                    assert m == "OSA" and wire["tools"][0]["function"]["name"] == "build"
                    return reply(
                        "build",
                        positions=[
                            dict(
                                role="implement" if not i else "verify",
                                scope=[],
                                check="none",
                                after=0,
                            )
                            for i in range(size)
                        ],
                        integrator=1,
                        first=1,
                        channels="bidirectional_star",
                    )

            result = open_team(Script(), self.t.task)
            self.assertEqual(len(result["plan"]["team"]), size)
            self.assertEqual(result["plan"]["integrator"], "A")

    def test_orphaned_order_and_early_swap(self):
        t = self.t
        prev = alternatives(t, 999999)["pause_B"]
        t.send(dict(author="B", recipient="A", id="F1", message="claim", tree="base", sent_at=0))
        with self.assertRaises(ValueError):
            apply(t, prev)
        self.assertEqual(t.pending("B"), ["F1"])
        with self.assertRaises(ValueError):
            t.seen("F1", "B", "wrong")
        self.assertEqual(t.before_finish(1), [])
        self.assertEqual(t.events[-1]["status"], "abandoned")
        t.seen("F1", "A", "response")
        self.assertTrue(t.can_pause("B"))
        self.assertEqual(t.work["P2"]["status"], "assigned")
        self.assertFalse(t.messages["F1"]["patch"])

    def test_closed_claim_not_verification(self):
        t = self.t
        t.step(
            dict(
                member="A",
                before="base",
                after="tree",
                actions=[dict(tool="terminal")],
                status="paused",
                turn_tokens=300,
                visible={},
            )
        )
        src = t.last_action["A"]
        for m, tree, n in [("B", "tree", 3), ("A", "base", 3), ("A", "tree", 0)]:
            with self.assertRaises(ValueError):
                t.receipts(m, tree, src, "verified", tests=n)
        with self.assertRaises(ValueError):
            t.receipts("A", "tree", src, "adopted")
        self.assertNotIn(
            "CHANGE", [x["function"]["name"] for x in decision_wire(t, 1, "T1")["tools"]]
        )
        snapshot = deepcopy(t.events)
        decision_wire(t, 1000000, "T1")
        self.assertEqual(t.events, snapshot)
