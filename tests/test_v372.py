from unittest import TestCase
from proworksim_coding import evidence, advice, runtime_contract


def sample(tag, scope="any", word="test"):
    return dict(
        id=word, trigger=tag, scope=scope, action=word, expected="observed", unless="already done"
    )


class Selection(TestCase):
    def test_blocker_is_not_reversion(self):
        cards = [
            sample("blocked", "reverted", "T01"),
            sample("blocked", "setup", "T04"),
            sample("blocked", "import", "import"),
        ]
        self.assertEqual(
            advice.select(cards, {"blocked": {"import": ["P1"]}}, [])[1]["matched_ids"], ["import"]
        )
        self.assertEqual(
            advice.select([sample("blocked")], {"blocked": {"import": ["P1"]}}, [])[0], []
        )

    def test_order_freshness_diversity(self):
        rows = [
            sample("regression", word="R"),
            sample("repeated_check", "paired_pass", "C"),
            sample("blocked", "import", "I"),
            sample("regression", word="B"),
        ]
        signals = {
            "regression": {"any": [["v", "1"]]},
            "blocked": {"import": ["a"]},
            "repeated_check": {"paired_pass": [2]},
        }
        a, meta = advice.select(rows, signals, [])
        b, _ = advice.select(list(reversed(rows)), signals, [])
        self.assertEqual(a, b)
        self.assertEqual([c["trigger"] for c in a], ["regression", "repeated_check"])
        history = [dict(meta, experience_ids=[c["id"] for c in a])]
        self.assertEqual([c["id"] for c in advice.select(rows, signals, history)[0]], ["I"])
        self.assertEqual(advice.select(rows, {"regression": signals["regression"]}, history)[0], [])
        self.assertTrue(advice.select(rows, {"regression": {"any": [["v2", "1"]]}}, history)[0])
        self.assertNotIn("scope", a[0])

    def test_source_change(self):
        self.assertIsNone(advice.source_key({"tests/test_view.py": "abc", "tmp.bak": "x"}))
        self.assertEqual(
            advice.source_key({"lib/a.py": "v", "tests/t.py": "1"}),
            advice.source_key({"lib/a.py": "v"}),
        )

    def test_unreturned_not_automatically_empty(self):
        state = dict(
            owner_tree="v",
            open_checks={"open_failures": []},
            progress_view=dict(signals=[], active={}),
        )
        ev = dict(
            actor="B",
            event_type="assignment_result",
            status="unreturned",
            work_package="P2",
            handoff={"receipts": [1]},
        )
        self.assertEqual(
            advice.conditions(state, [ev], None), {"unreturned": {"with_check": ["P2"]}}
        )
        self.assertFalse(
            advice.conditions(state, [ev, dict(actor="A", event_type="context_presented")], None)
        )


class Interface(TestCase):
    def result(self, output, code):
        raw = dict(
            mode="run",
            target="tests/app/test_one.py",
            runs=[dict(tree="v", output=output, exit_code=code)],
        )
        return evidence.structured_check(
            raw, dict(runner="django", command="python tests/runtests.py"), "v", "v"
        )

    def test_discovery(self):
        prefix = "unittest.loader._FailedTest\nModuleNotFoundError: No module named "
        tail = "\nRan 1 test in 0.1s\nFAILED (errors=1)"
        for text, code, label in [
            (prefix + "'pytest'" + tail, 1, "import_error"),
            (prefix + "'app.test_one'" + tail, 1, "target_not_found"),
            ("Ran 0 tests in 0.1s\nOK", 0, "zero_collected"),
            ("", -1, "timeout"),
            ("", None, "runner_error"),
            ("Ran 1 test in 0.1s\nFAILED (failures=1)", 1, "assertion_failed"),
            ("Ran 1 test in 0.1s\nOK", 0, "passed"),
        ]:
            result = evidence.check_feedback(self.result(text, code))
            self.assertEqual(result["outcome"], label)
            self.assertEqual(result["counted"], label in ("assertion_failed", "passed"))
        self.assertNotIn(
            "Find a function",
            evidence.check_feedback(self.result(prefix + "'pytest'" + tail, 1))["note"],
        )

    def test_decline_only(self):
        cap = dict(finish=True, decline=True)

        def reply(name):
            return {"choices": [{"message": {"tool_calls": [{"function": {"name": name}}]}}]}

        self.assertTrue(runtime_contract.reconsider_decline(reply("decline"), cap))
        self.assertFalse(
            runtime_contract.reconsider_decline(reply("decline"), dict(cap, finish=False))
        )
        self.assertFalse(runtime_contract.reconsider_decline(reply("finish"), cap))
        self.assertFalse(runtime_contract.reconsider_decline(dict(stop=True), cap))
