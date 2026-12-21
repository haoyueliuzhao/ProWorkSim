"""Regress actual opening proposals and require strict rejection of invalid obligations."""

from pathlib import Path
from unittest import TestCase
from copy import deepcopy
import json
from proworksim_coding.adaptive import compile_answer, tools
from proworksim_coding.temporal import Timeline
from proworksim_coding.opening_contract import filter_contacts, feedback
from proworksim_coding.coordination import edges

ROOT = Path(__file__).resolve().parents[1]


def fixture():
    for case in json.loads((ROOT / "artifacts/local-v353-review/openings.json").read_bytes())[
        "cases"
    ]:
        n = 3 if case["task"].startswith("django") else 4
        t = Timeline(
            dict(
                adaptive=True,
                reliable=True,
                flow=True,
                base_tree="base",
                requirements={f"R{i + 1}": "anchor" for i in range(n)},
            )
        )
        spec = tools(t, [])[0]["function"]["parameters"]
        for row in case["attempts"]:
            yield t, spec, row


def reply(d):
    return dict(
        choices=[
            dict(
                finish_reason="tool_calls",
                message=dict(
                    tool_calls=[dict(function=dict(name="BUILD", arguments=json.dumps(d)))]
                ),
            )
        ]
    )


class Openings(TestCase):
    def test_replay(self):
        accepted = 0
        for t, spec, row in fixture():
            data = row.get("build")
            if data is None:
                raw = {"choices": [{"finish_reason": "length", "message": {}}]}
            else:
                raw = reply(data)
            saved = deepcopy(raw)
            answer, removed = filter_contacts(raw, spec)
            self.assertEqual(saved, raw)
            if row["failure"] == "contacts_only":
                plan = compile_answer(answer, t, [])["plan"]
                self.assertEqual(removed, row["removed_contacts"])
                self.assertEqual(plan["integrator"], data["integrator"])
                for p in data["team"]:
                    self.assertTrue(
                        all(
                            (p["member"], c) in edges(plan)
                            for c in p["contacts"]
                            if [p["member"], c] not in removed
                        )
                    )
                accepted += 1
            else:
                with self.assertRaises(ValueError):
                    compile_answer(answer, t, [])
                fix = feedback(data, spec, row["original_error"])
                msg = str(fix["errors"])
                if row["failure"] == "needs":
                    self.assertIn("producer", msg)
                    self.assertIn("R3", msg)
                    self.assertEqual(fix["previous_build"], data)
                if row["failure"] == "team_type":
                    self.assertIn("expected array", msg)
                    self.assertIn("integrator", msg)
                if row["failure"] == "schema_scope":
                    for k in ("scope", "cycle", "integrator"):
                        self.assertIn(k, msg)
        self.assertEqual(accepted, 4)

    def test_missing_draft_distinguishes_integrator(self):
        t, spec, _ = next(fixture())
        correction = feedback(None, spec, "output limit")
        self.assertNotIn("previous_build", correction)
        self.assertIn("integrator ID", correction["instruction"])
        self.assertIn("integrate for", correction["instruction"])

    def test_never_infer_ownership(self):
        t, spec, row = next(fixture())
        for update in [dict(integrator="D"), dict(next="D")]:
            answer, _ = filter_contacts(reply(dict(row["build"], **update)), spec)
            with self.assertRaises(ValueError):
                compile_answer(answer, t, [])
        for field, value in [
            ("deliver_to", "D"),
            ("needs", [dict(producer="D", kind="patch", wait="hard")]),
            ("role", "verify"),
            ("contacts", "B"),
        ]:
            data = deepcopy(row["build"])
            data["team"][0][field] = value
            answer, _ = filter_contacts(reply(data), spec)
            with self.assertRaises(ValueError):
                compile_answer(answer, t, [])
