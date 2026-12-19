import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from jsonschema import Draft202012Validator

from proworksim import software_repair_order as orders
from proworksim import software_team_v333r5 as team
from proworksim import software_repair_tools as tools
from proworksim import software_coding_surface as original


class Contracts(TestCase):
    def setUp(self):
        self.catalog = tools.Catalog(team.POOL, True)

    def test_both_catalog_and_visible_schema(self):
        for name in ("run_tests", "run_patch_review_tests"):
            for frontend in ("sympy", "django", "pytest", "full_only"):
                fn = next(
                    f["function"] for f in self.catalog.wire() if f["function"]["name"] == name
                )
                tools.constrain(fn, frontend)
                check = Draft202012Validator(fn["parameters"])
                extra = {"patch_id": "p"} if name == "run_patch_review_tests" else {}
                self.assertTrue(check.is_valid(extra))
                self.assertTrue(check.is_valid(dict(extra, selection={"kind": "full"})))
                for selection in [
                    {"kind": "full", "targets": ["a"]},
                    {"kind": "full", "keyword": "a"},
                    {"kind": "sympy", "markers": "a"},
                ]:
                    args = dict(extra, selection=selection)
                    self.assertFalse(check.is_valid(args))
                    self.assertFalse(self.catalog.validators[name].is_valid(args))
                if frontend != "full_only":
                    self.assertTrue(
                        check.is_valid(
                            dict(extra, selection=dict(kind=frontend, targets=["test_a"]))
                        )
                    )
                self.assertEqual(
                    check.is_valid(dict(extra, selection=dict(kind="sympy", keywords=["sample"]))),
                    frontend == "sympy",
                )
        self.assertEqual(original.VERSION, "coding-surface-r6")

    def test_path_and_position(self):
        v = self.catalog.validators["read_file"]
        self.assertTrue(v.is_valid(dict(path="a/b.py", start_line=1)))
        self.assertTrue(v.is_valid(dict(path="a/b.py", cursor="123:a")))
        self.assertFalse(v.is_valid(dict(path="a/b.py", cursor="123:a", start_line=1)))
        for path in ("/tmp/file.py", "../f", "x/../f", ".git/config", "foo//bar", "a/./b", "a/"):
            self.assertFalse(v.is_valid(dict(path=path)), path)
        self.assertEqual(
            tools.suggestions("a/missing.py", ["a/source.py"], ["a/private.py", "a/source.py"]),
            ["a/source.py"],
        )

    def test_only_expire_source_cursors(self):
        def pair(ref, cursor, **args):
            return [
                dict(
                    role="assistant",
                    tool_calls=[
                        dict(
                            id=cursor,
                            function=dict(
                                name="read_file",
                                arguments=json.dumps(dict(path="f", cursor=cursor, **args)),
                            ),
                        )
                    ],
                ),
                dict(
                    role="tool",
                    name="read_file",
                    tool_call_id=cursor,
                    content=json.dumps(
                        dict(
                            result=dict(
                                source_reference=ref,
                                next_cursor=cursor,
                                text="source kept",
                                continue_read={"arguments": {"cursor": cursor}},
                            )
                        )
                    ),
                ),
            ]

        before = dict(object_id="a", version_id="v1")
        after = dict(before, version_id="v2")
        messages = (
            pair(before, "invalid")
            + pair(after, "valid")
            + pair(before, "pinned", patch_id="p1")
            + pair(dict(before, object_id="b"), "other")
        )
        kept = json.dumps(messages[2:])
        tools.scrub(messages, after)
        self.assertNotIn("invalid", messages[0]["tool_calls"][0]["function"]["arguments"])
        self.assertNotIn("invalid", messages[1]["content"])
        self.assertEqual(messages[1]["tool_call_id"], "invalid")
        self.assertIn("source kept", str(messages))
        self.assertEqual(kept, json.dumps(messages[2:]))


class Order(TestCase):
    def setUp(self):
        self.order = dict(
            id="repair1",
            editor="a",
            stage="assigned",
            attempts=0,
            correction="unused",
            packages=["p"],
            start_version="v1",
            product_version=None,
            evidence=[dict(sequence=7)],
            checks=[],
        )
        self.source = dict(object_id="a", version_id="v2")
        self.test = dict(
            worker_id="a",
            source_reference=self.source,
            test_sequence=10,
            execution_status="PASSED",
            executed_case_count=1,
            test_command=["runner", "unit"],
            selection=dict(kind="pytest"),
            test_basis="src1",
        )
        self.audit = dict(
            tests={"7": dict(self.test, test_sequence=7, execution_status="FAILED")},
            public_case_journals={"7": {"failed": {"case": {}}}, "10": {"passed": ["case"]}},
        )
        self.w = SimpleNamespace(
            audit_state=lambda: self.audit,
            org_current_identity=lambda a: dict(source_reference=self.source),
        )

    def advance(self, tool, ok=True, **result):
        orders.advance(
            self.order,
            self.w,
            dict(
                decision=dict(action=tool, arguments=dict(path="src/a.py")),
                response=dict(ok=ok, result=result),
            ),
        )

    def test_one_retry_after_navigation(self):
        self.advance("read_file")
        self.advance("read_file", False)
        self.assertEqual(self.order["correction"], "pending")
        self.assertNotIn("private_hint", orders.public(self.order))
        self.advance("read_file", False)
        self.advance("read_file", False)
        self.assertEqual(self.order["correction"], "consumed")

    def test_closing_and_stale_order_take_precedence(self):
        self.advance("read_file", False)
        snapshot = dict(
            available_tokens=5 * team.BOUND, remaining_attempts=3, remaining_decisions=3
        )
        self.w.protocol = lambda: dict(terminal=None)
        self.w.organization_active_members = lambda: {"a"}
        self.w._editable_packages = lambda a: ["p"]
        rt = SimpleNamespace(
            prepared=SimpleNamespace(world=self.w),
            roles={"a": dict(repair_order=self.order)},
            stopped=set(),
            work_ended=set(),
            waiting={},
            team_budget=SimpleNamespace(snapshot=lambda: snapshot),
            delivery_window=lambda _: None,
        )
        with patch.object(team.history, "share_state", return_value=dict(version="v1")):
            self.assertEqual(team.Runtime.correction(rt), "a")
            rt.waiting = {"a": True}
            self.assertIsNone(team.Runtime.correction(rt))
            rt.waiting = {}
            rt.delivery_window = lambda _: ("a", team.BOUND)
            self.assertIsNone(team.Runtime.correction(rt))
            rt.delivery_window = lambda _: None
            snapshot["available_tokens"] = 2 * team.BOUND
            self.assertIsNone(team.Runtime.correction(rt))
        snapshot["available_tokens"] = 5 * team.BOUND
        with patch.object(team.history, "share_state", return_value=dict(version="v2")):
            self.assertIsNone(team.Runtime.correction(rt))

    def test_exact_recheck(self):
        self.advance("replace_file", source_reference=self.source)
        for change in [
            dict(worker_id="b"),
            dict(source_reference=dict(self.source, version_id="v1")),
            dict(test_basis="rewritten"),
            dict(selection={}),
            dict(executed_case_count=0),
        ]:
            self.advance("run_tests", executed=True, versioned_test=dict(self.test, **change))
            self.assertFalse(self.order["checks"])
        self.audit["public_case_journals"]["10"]["passed"] = ["unrelated"]
        self.advance("run_tests", executed=True, versioned_test=self.test)
        self.assertFalse(self.order["checks"])
        self.audit["public_case_journals"]["10"]["passed"] = ["case"]
        self.advance("run_tests", executed=True, versioned_test=self.test)
        self.assertEqual(self.order["stage"], "original_failures_rechecked")
        self.advance("replace_file", source_reference=dict(self.source, version_id="v3"))
        self.assertFalse(self.order["checks"])
        self.assertEqual(self.order["stage"], "edited_awaiting_check")
