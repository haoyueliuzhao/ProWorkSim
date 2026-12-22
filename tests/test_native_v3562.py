"""Check the actual decoder rather than a second, more permissive test schema."""

import json
from unittest import TestCase
from proworksim_coding.compact import schedule_tools
from proworksim_coding.decision_contract import contract, decode, wire
from proworksim_coding.temporal import Timeline
from proworksim_coding.contracts import waiting
from proworksim_coding.graph_window import initialize
from proworksim_coding.worker import protect_session


def reply(op, **args):
    return dict(
        choices=[
            dict(
                message=dict(tool_calls=[dict(function=dict(name=op, arguments=json.dumps(args)))])
            )
        ]
    )


def timeline():
    return Timeline(
        dict(
            instance_id="probe",
            panel3562="A3",
            base_tree="base",
            contract_v354=True,
            flow=True,
            reliable=True,
            trial356=True,
            adaptive=True,
            factor="G01",
            requirements={"R1": "repair"},
        )
    )


class Compact(TestCase):
    def test_sizes(self):
        for n in range(1, 5):
            t = timeline()
            roster = [
                dict(member=m, objective="Different " + m, expected_output="Evidence " + m)
                for m in "CBAD"[:n]
            ]
            result = decode(reply("PLAN_WORK", team=roster), t)
            t.graph(result["plan"], 1)
            self.assertEqual(t.plan["integrator"], "C")
            self.assertEqual(len(t.package), n)
            self.assertEqual(t.work[t.package["C"]]["expected"], "Evidence C")
            self.assertFalse(any(p["needs"] or p["contacts"] for p in t.plan["team"]))
            self.assertEqual(set(t.routing("C")["direct"]), set(t.package) - {"C"})
            self.assertEqual(
                set(
                    json.loads(
                        wire(t, dict(organization=t.plan, recent=[]))["messages"][1]["content"]
                    )["organization"]
                ),
                {"owner", "assignments", "interaction"},
            )

    def test_bad_roster(self):
        t = timeline()
        row = dict(member="A", objective="first", expected_output="candidate")
        for invalid in (
            dict(row, member="B"),
            dict(row, objective="duplicate ID"),
            dict(row, member="B", objective=" "),
            dict(row, role="implement"),
        ):
            with self.assertRaises(ValueError):
                decode(reply("PLAN_WORK", team=[row, invalid]), t)
            self.assertIsNone(t.plan)

    def test_schedule(self):
        t = timeline()
        initialize(t, None, "K")
        t.emit("transition", "controller")
        t.emit("produced", "A")
        self.assertEqual(schedule_tools(t), contract(t))
        with self.assertRaises(ValueError):
            decode(reply("NEXT_B", evidence_ids=[1]), t)
        self.assertEqual(decode(reply("NEXT_B", evidence_ids=[len(t.events)]), t)["order"], ["B"])
        self.assertEqual(decode(reply("KEEP"), t)["plan"], t.plan)
        with self.assertRaises(ValueError):
            decode(reply("NEXT_D"), t)

    def test_blocker(self):
        t = timeline()
        initialize(t, None, "K")

        def send(fid, sender, receiver, **details):
            t.send(
                dict(
                    id=fid,
                    author=sender,
                    recipient=receiver,
                    message="evidence",
                    details=details,
                    tree="base",
                    sent_at=0,
                )
            )

        send("F1", "A", "B")
        self.assertFalse(waiting(t, "A"))
        send("F2", "A", "B", needs_input="report")
        self.assertTrue(waiting(t, "A"))
        send("F3", "B", "A", needs_input="patch")
        self.assertFalse(waiting(t, "B"))
        self.assertTrue(waiting(t, "A"))
        t.messages["F2"]["seen"] = 1
        send("F4", "B", "A", reply_to="F2")
        self.assertFalse(waiting(t, "A"))

    def test_terminal(self):
        r = reply("terminal", command="pkill -9 -f python")
        changes = []
        protect_session(r, changes)
        self.assertEqual(changes, ["blocked_broad_process_stop"])
        self.assertNotIn("pkill", str(r))
        r = dict(choices=[dict(message=dict(content="</function>\n</tool_call>"))])
        protect_session(r, changes)
        self.assertIsNone(r["choices"][0]["message"]["content"])

    def test_lifecycle(self):
        t = timeline()
        initialize(t, None, "K")
        q = json.loads(wire(t, dict(recent=[], organization=t.plan))["messages"][1]["content"])
        self.assertEqual(q["eligible"], ["A", "B"])
        self.assertNotIn("angles", q)
        self.assertFalse(any(r["function"]["name"] == "CHANGE_STRUCTURE" for r in contract(t)))

    def test_reservation(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from proworksim_coding.model import Local
        from proworksim_coding.reliability import TURN

        with TemporaryDirectory() as d:
            model = Local(None, Path(d), budget=2 * TURN)
            model.delivery_owner = "A"
            model.delivery_floor = 2 * TURN
            model.post = lambda url, body: (
                {"count": 500}
                if url == "/tokenize"
                else dict(model=model.model, usage={"total_tokens": 700})
            )
            for m in ("B", "OSA"):
                self.assertTrue(model(m, dict(messages=[]))["stop"])
            self.assertEqual(model.used, 0)
            self.assertEqual(model("A", dict(messages=[]))["usage"]["total_tokens"], 700)
            self.assertEqual(model.used, 700)
