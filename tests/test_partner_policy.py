from unittest import TestCase
from test_native_v3562 import timeline, reply
from proworksim_coding.partner_policy import assess
from proworksim_coding.graph_window import GraphWindow, initialize


class PolicyTests(TestCase):
    def setup_case(self):
        t = timeline()
        t.task.update(sfd="D", panel3562="A1", issue="public issue", arm="K")
        initialize(t, None, "K")
        self.w = GraphWindow("K", None)
        return t

    def run_case(self, t, answers):
        class Model:
            remaining = 4000000

            def __call__(self, m, wire):
                allowed = [x["function"]["name"] for x in wire["tools"]]
                self.options.append(allowed)
                op, data = answers.pop(0)
                return dict(reply(op, **data), id="id")

        m = Model()
        m.options = []
        op = assess(self.w, t, m)
        return op, m.options

    def inject(self, t, text):
        f = "F" + str(1 + len(t.messages))
        t.messages[f] = dict(
            tree=t.current["B"], patch=False, claim=text, author="B", recipient="A", seen=None
        )
        t.emit("send", "B", "A", mode="explicit", finding=f)

    def test_result_only(self):
        t = self.setup_case()
        self.assertEqual(self.run_case(t, []), (None, []))
        self.inject(t, "observation")
        self.assertEqual(self.run_case(t, [("KEEP", {"reason": "record only"})])[0], "KEEP")
        self.inject(t, "observation")
        self.assertEqual(self.run_case(t, []), (None, []))
        t.task["sfd"] = "F"
        self.inject(t, "another")
        self.assertEqual(self.run_case(t, []), (None, []))

    def test_correction_and_end(self):
        t = self.setup_case()
        self.inject(t, "observation")
        op, menus = self.run_case(t, [("KEEP", {"extra": 1}), ("END_B", {})])
        self.assertIsNone(op)
        self.assertEqual(menus[-1], ["KEEP"])
        self.assertIn("B", t.package)
        self.inject(t, "new")
        self.assertEqual(self.run_case(t, [("END_B", {})])[0], "END_B")
        self.assertEqual(set(t.package), {"A"})
        self.assertIn("F1", t.messages)

    def test_reassign(self):
        t = self.setup_case()
        before = t.plan["work"]["A"]
        self.inject(t, "one")
        p = dict(requirement=next(iter(t.task["requirements"])), gap="entry_path")
        self.assertEqual(self.run_case(t, [("REASSIGN", p)])[0], "REASSIGN")
        self.assertEqual(before, t.plan["work"]["A"])
        self.assertIn("entry", t.plan["work"]["B"]["objective"])
        self.inject(t, "two")
        self.assertEqual(self.run_case(t, [("REASSIGN", p)])[0], "KEEP")
        self.assertEqual(t.graph_version, 2)
