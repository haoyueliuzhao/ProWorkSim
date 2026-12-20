from copy import deepcopy
from unittest import TestCase

from proworksim_coding.coordination import decide, dimensions, normalize, view, fixed
from proworksim_coding.managed import public_state, lead_batch, deactivate
from proworksim_coding.worker import project_wire, target, finish_item


def make_person(m):
    return dict(member=m, role="diagnose", scope=["R1"], check="boundary", contacts=[])


class Protocol(TestCase):
    def test_reachable_vs_active_and_frozen_schema(self):
        plan = fixed()
        plan["team"].extend([make_person("C"), make_person("D")])
        plan["team"][0]["contacts"] = ["B", "C"]
        route = view(plan, "A", 3, {}, True)
        self.assertEqual(route["direct"], ["B", "C"])
        self.assertEqual(route["requestable"], ["D"])
        wire = dict(
            tools=[
                dict(
                    function=dict(
                        name=name, parameters=dict(properties={}, required=[]), description=""
                    )
                )
                for name in ("share", "request_channel")
            ],
            messages=[],
        )
        projected = project_wire(deepcopy(wire), route)
        self.assertEqual(projected["tools"][0]["function"]["parameters"]["required"], ["recipient"])
        self.assertIsNone(target("", route["direct"]))
        self.assertIsNone(target("D", route["direct"]))
        after = deactivate(plan, {"B", "C", "D"})
        alone = view(after, "A", 4, {}, True)
        self.assertEqual(project_wire(wire, alone)["tools"], [])
        self.assertFalse(alone["requestable"])
        self.assertNotIn("Send A", alone["context"])
        self.assertNotIn("B", str(after))
        self.assertEqual(
            finish_item(dict(tree="t", digest="d", patch="abc"), "A", {("A", "d")}), dict(tree="t")
        )

    def test_dimensions_transfer_priority_and_invalid_edges(self):
        raw = dict(choice="CHANGE", focus="integration", **fixed(), priority="B")
        raw["team"][0]["after"] = "B"
        raw["team"][0]["scope"] = ["R1"]
        raw["integrator"] = "B"
        raw["team"][1]["role"] = "integrate"
        obj = normalize(raw, {"R1": "public"}, list("AB"), True)
        self.assertEqual(lead_batch(obj["plan"], None), ["B"])
        self.assertEqual(dimensions(obj["plan"])["D6"], "B")
        self.assertEqual(view(obj["plan"], "B", 5, {}, True)["direct"], ["A"])
        with self.assertRaises(ValueError):
            normalize(raw, {}, list("AB"), True)
        with self.assertRaises(ValueError):
            normalize(raw, {"R1": "public"}, ["A"], False)
        raw["team"][1]["after"] = "A"
        with self.assertRaises(ValueError):
            normalize(raw, {"R1": "public"}, list("AB"), True)

    def test_public_state_links_claims_without_certifying_them(self):
        state = public_state(
            dict(requirements={"R1": "example"}),
            fixed(),
            {"A": {"recent_file_hints": ["q"]}, "B": {"recent_file_hints": ["q"]}},
            {"F1": dict(requirement_id="R1", interpretation="passed")},
            set(),
            set(),
            1,
        )
        self.assertEqual(state["overlaps"][0]["overlapping_file_hints"], 1)
        self.assertEqual(state["obligations"]["R1"]["reports"], ["F1"])
        self.assertEqual(state["obligations"]["R1"]["satisfaction"], "unconfirmed")

    def test_no_fake_opening(self):
        class Invalid:
            remaining = 3000000

            def __call__(self, member, wire):
                return dict(usage=dict(total_tokens=100), choices=[])

        result = decide(
            Invalid(),
            dict(issue="public", requirements={"R1": "example"}),
            None,
            {},
            set(),
            ["opening"],
        )
        self.assertEqual(result["status"], "invalid")
        self.assertEqual(len(result["attempts"]), 2)
