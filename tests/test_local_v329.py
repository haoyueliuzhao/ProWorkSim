from unittest import TestCase
from proworksim import software_team_v329 as v


class Organization(TestCase):
    def test_public_claim_and_patch_provenance(self):
        event = dict(
            sequence=1,
            actor_id=v.C,
            recipient=v.A,
            task_id="w",
            body="Finding: gap\nCounterexample: other",
            notes="private data",
        )
        finding = v.statement(event, {}, {"version_id": "v3"})
        other = v.statement(dict(event, sequence=2, actor_id=v.B), dict(first_peer_signal=True), {})
        frames = v.independent(
            dict(organization_findings=[finding, other]),
            {"patch-1": dict(author=v.B, source_reference={}, task_snapshots={"w": {}})},
            [],
        )
        self.assertEqual(frames["products"][0]["state"], "published_only")
        self.assertNotIn("private data", str(frames))
        self.assertEqual(frames["findings"][1]["overlap"], [1])
        self.assertEqual(frames["findings"][1]["independence"], "prior_peer_signal")
        self.assertEqual(frames["findings"][0]["adoption"], "unknown")

    def test_new_finding_only_once(self):
        monitor = v.Fit()
        g = dict(members={v.A: "live", v.B: "live"}, work={}, roles={}, version=1, priority=[])
        o = dict(
            worker_id=v.B,
            decision=dict(
                action="send_message", arguments=dict(body="Finding: different path", recipient=v.A)
            ),
            response=dict(ok=True, result=dict(message_sequence=12)),
        )
        monitor.update(g, 1, o, None, None, [], [])
        o["response"]["result"]["message_sequence"] = 13
        monitor.update(g, 2, o, None, None, [], [])
        self.assertEqual(len(monitor.items), 1)
        o["response"]["ok"] = False
        o["decision"]["arguments"]["body"] = "Finding: another fact"
        monitor.update(g, 3, o, None, None, [], [])
        self.assertEqual(len(monitor.items), 1)

    def test_fourth_join_and_combined_duties(self):
        g = dict(
            members={m: "live" for m in v.POOL[:3]},
            roles={},
            work={
                "w": dict(
                    owner=v.A,
                    reviewer=None,
                    children=[],
                    completed=False,
                    scope=["R1"],
                    authors=[],
                    dependencies=[],
                )
            },
        )

        def joined(menu):
            return {
                o["member"]
                for ch in menu.values()
                for o in ch["operations"]
                if o["operation"] == "JOIN"
            }

        self.assertFalse(joined(v.graph.menu(g, "O-DYNAMIC")))
        choices = v.graph.menu(g, "O-DYNAMIC", v.POOL)
        self.assertEqual(joined(choices), {v.D})
        self.assertIn(
            {"D1", "D3", "D5", "D7"},
            [{o["dimension"] for o in x["operations"]} for x in choices.values()],
        )
        g["members"][v.D] = "live"
        self.assertFalse(joined(v.graph.menu(g, "O-DYNAMIC", v.POOL)))
