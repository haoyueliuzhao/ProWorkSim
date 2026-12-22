from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import json

from test_native_v3562 import timeline, reply
from proworksim_coding.decision_contract import decode, decide, wire
from proworksim_coding.independence import (
    first,
    frontier,
    intervention,
    journal,
    observe,
    private,
    project,
    routes,
    visible_reviews,
)


def scenario():
    t = timeline()
    t.task.update(evidence_arm="B2", run_id="one", actor_head="head")
    plan = decode(
        reply(
            "PLAN_WORK",
            team=[dict(member="A", focus="behavior"), dict(member="B", focus="verification")],
        ),
        t,
    )["plan"]
    t.graph(plan, 1)
    return t


class ProtocolTests(TestCase):
    def test_goal_and_menu(self):
        t = timeline()
        t.task.update(evidence_arm="B2")
        with self.assertRaises(ValueError):
            decode(
                reply(
                    "PLAN_WORK",
                    team=[dict(member="A", focus="behavior", objective="replace issue")],
                ),
                t,
            )
        t = scenario()
        self.assertIn("Implement the requested change", t.plan["work"]["A"]["objective"])
        menu = wire(t, dict(recent=[]))
        keep = menu["tools"][0]["function"]
        self.assertIn("exactly {}", keep["description"])
        self.assertEqual(keep["parameters"]["properties"], {})
        self.assertEqual(decode(reply("KEEP"), t)["action"], "KEEP")
        self.assertEqual(decode(reply("ABSTAIN", reason="cost"), t)["action"], "ABSTAIN")
        self.assertEqual(decode(reply("NEXT_B"), t)["order"], ["B"])
        for r in [
            reply("KEEP", reason="wait"),
            reply("NEXT_C"),
            reply("ABSTAIN"),
            reply("NEXT_A", evidence_ids=[777]),
        ]:
            with self.assertRaises(ValueError):
                decode(r, t)

    def test_no_decision_retry(self):
        t = scenario()

        class Model:
            remaining = 4900000
            n = 0

            def __call__(self, m, req):
                self.n += 1
                return dict(reply("KEEP", reason="wait"), id="invalid", usage=dict(total_tokens=42))

        model = Model()
        self.assertIsNone(decide(t, model, dict(recent=[])))
        self.assertEqual(model.n, 1)
        self.assertEqual(t.events[-1]["status"], "invalid")

    def test_freeze_and_visibility(self):
        t = scenario()
        self.assertTrue(private(t, "B"))
        s = dict(
            coordination={},
            current_tree="base",
            active_products={"A": "secret"},
            team_work={"A": "secret"},
            pending_handoffs=["F3"],
        )
        route = t.routing("B")
        project(t, "B", route, s, "old")
        self.assertNotIn("secret", json.dumps(s))
        self.assertEqual(route["direct"], [])
        t.emit("action", "B", tools=["file_editor"], requests=["r"])
        t.last_action["B"] = t.emit("action", "B", tools=["record_evidence"])
        opts = dict(
            evidence_notes=[
                dict(stage="first", source=t.last_action["B"] - 1, hypothesis="unknown")
            ]
        )
        observe(t, "B", opts)
        self.assertFalse(private(t, "B"))
        self.assertTrue(private(t, "A"))
        f = deepcopy(first(t, "B"))
        with self.assertRaises(ValueError):
            observe(t, "B", opts)
        self.assertEqual(f, first(t, "B"))
        with TemporaryDirectory() as folder:
            journal(Path(folder), t)
            journal(Path(folder), t)
            rows = (Path(folder) / "events.jsonl").read_text().splitlines()
            self.assertEqual(len({json.loads(x)["idempotency_key"] for x in rows}), len(t.events))

    def test_delivery_and_frontier(self):
        t = scenario()
        self.assertEqual(routes(t, "A", []), ["B"])
        self.assertEqual(routes(t, "B", []), ["A"])
        actor = "B"
        t.messages["F1"] = dict(tree="peer", author="A", recipient=actor, seen=1, file_seen=1)
        old = frontier(t)
        t.messages["F2"] = dict(t.messages["F1"], seen=2)
        self.assertEqual(old, frontier(t))
        with self.assertRaises(ValueError):
            observe(t, actor, dict(artifact_reviews=[dict(finding="F1", tree="wrong")]))
        t.current["A"] = "peer"
        observe(
            t,
            actor,
            dict(artifact_reviews=[dict(finding="F1", target="x", status="passed", tree="peer")]),
        )
        self.assertNotEqual(old, frontier(t))
        self.assertTrue(visible_reviews(t, "A")[0]["current"])
        t.current["A"] = "new"
        self.assertFalse(visible_reviews(t, "A")[0]["current"])

    def test_packet(self):
        p = dict(
            packet=dict(
                fields=dict(
                    source="B", version="abc", report="counterexample", details={"evidence": "obs"}
                ),
                artifact={"tree": "abc"},
            )
        )
        self.assertEqual(intervention(p, "C0"), ("", None))
        plain, file1 = intervention(p, "C1")
        structured, file2 = intervention(p, "C2")
        for field in ("counterexample", "obs", "abc"):
            self.assertIn(field, plain)
            self.assertIn(field, structured)
        self.assertIsNone(file1)
        self.assertEqual(file2, {"tree": "abc"})
