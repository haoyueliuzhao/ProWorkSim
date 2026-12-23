import unittest
from types import SimpleNamespace
from jsonschema import Draft7Validator
from proworksim_coding.owner_feedback import work_gap
from proworksim_coding.public_checks import public_contract, checked_public


class Gap(unittest.TestCase):
    def test_receipts(self):
        t = SimpleNamespace(
            task=dict(base_tree="base"),
            registry=dict(current_files={"A": {"a.py": "id"}}),
            current={"A": "now"},
            messages={},
            events=[],
        )

        def check(tree, status, tests=3):
            t.events.append(
                dict(
                    event_id=len(t.events) + 1,
                    event_type="check_result",
                    actor="A",
                    project_version=tree,
                    method="compare",
                    test_target="public",
                    status=status,
                    tests=tests,
                    invocation="target-1",
                    reference=dict(tree="base", status="passed", tests=3, invocation="target-1"),
                )
            )
            return work_gap(t)

        self.assertFalse(check("old", "passed")["latest_receipts"][0]["current"])
        self.assertFalse(check("now", "passed", 0)["latest_receipts"][-1]["usable"])
        self.assertFalse(check("now", "passed")["latest_receipts"][-1]["different_status"])
        self.assertTrue(check("now", "failed")["latest_receipts"][-1]["different_status"])
        self.assertEqual(check("now", "runner_error")["current_failed_targets"], ["public"])
        t.current["A"] = "next"
        self.assertFalse(work_gap(t)["current_failed_targets"])

    def test_peer_checkout(self):
        t = SimpleNamespace(
            task=dict(base_tree="base"),
            registry=dict(current_files={}),
            current={"A": "now"},
            messages={},
            events=[
                dict(
                    event_id=1,
                    event_type="artifact_review",
                    actor="B",
                    project_version="now",
                    result=dict(target="x", tree="old", status="passed", tests=2),
                )
            ],
        )
        self.assertFalse(work_gap(t)["latest_receipts"][0]["current"])

    def test_wire_contract(self):
        fn = dict(parameters=dict(properties={"rejection": {}}))
        public_contract(fn, ["F3"])
        params = fn["parameters"]
        validator = Draft7Validator(params)
        base = dict(mode="compare", target="t")
        for x in [
            dict(command="false"),
            dict(finding="F1"),
            dict(finding="F3", mode="run"),
            dict(rejection=""),
            dict(target=" "),
            dict(timeout="10s"),
            dict(timeout=False),
            dict(timeout=0),
            dict(timeout=1.5),
        ]:
            args = base | x
            self.assertFalse(validator.is_valid(args))
            self.assertFalse(checked_public(params, args)["executed"])
        for n in (90, 120, "120", 30):
            args = base | dict(finding="F3", timeout=n)
            self.assertTrue(validator.is_valid(args))
            self.assertIsNone(checked_public(params, args))
            self.assertEqual(args["timeout"], min(90, int(n)))
