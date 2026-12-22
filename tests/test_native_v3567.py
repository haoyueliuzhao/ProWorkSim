import unittest
from jsonschema import Draft7Validator
from proworksim_coding.runtime_contract import evidence_contract, evidence_error
from proworksim_coding.independence import observe
from test_native_v3564 import scenario


class EvidenceContract(unittest.TestCase):
    def test_first_or_compare(self):
        for initial in (True, False):
            route = dict(
                independent_gate=initial,
                evidence_arm="B2",
                source_ids=[4],
                pending_ids=["F4", "R7"],
            )
            spec = evidence_contract(route)
            validator = Draft7Validator(spec["parameters"])
            name = spec["name"]
            fields = (
                dict(source=4, observation="v", expected="x", hypothesis="unknown")
                if initial
                else dict(finding="F4", decision="reject", changed=False, observation="stale")
            )
            self.assertIsNone(evidence_error(route, name, fields))
            if initial:
                self.assertIsNone(
                    evidence_error(route, name, dict(fields, counterexample="", uncertainty=""))
                )
            for diff in [
                dict(finding="F4 details"),
                dict(changed="false"),
                dict(unknown=True),
                dict(source=6),
                dict(observation=" "),
                dict(finding="R7"),
                dict(decision="bad"),
            ]:
                obj = fields | diff
                error = evidence_error(route, name, obj)
                self.assertEqual(error is None, validator.is_valid(obj))
                if error:
                    self.assertFalse(error["state_changed"])
            for key in fields:
                obj = {k: v for k, v in fields.items() if k != key}
                self.assertEqual(evidence_error(route, name, obj)["field"], key)
            self.assertFalse(evidence_error(route, "wrong", fields)["retryable"])
            self.assertIsNone(evidence_contract(dict(route, pending_ids=[], source_ids=[])))

    def test_own_tree_idempotence_and_peer_authority(self):
        t = scenario()
        t.last_action["A"] = t.emit("action", "A")
        t.messages["F3"] = dict(
            recipient="A", seen=None, file_seen=None, sent=t.emit("send", "B", "A")
        )
        row = dict(
            evidence_notes=[
                dict(
                    stage="followup",
                    finding="F3",
                    decision="confirm",
                    changed=False,
                    observation="x",
                )
            ]
        )
        with self.assertRaises(ValueError):
            observe(t, "A", row)
        t.messages["F3"]["seen"] = t.emit("presented", "A", "F3")
        observe(t, "A", row)
        observe(t, "A", row)
        self.assertEqual(sum(e["event_type"] == "assessment_note" for e in t.events), 1)
