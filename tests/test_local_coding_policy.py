from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
import importlib.util
from pathlib import Path

from proworksim import software_coding_policy as policy
from proworksim import software_decision_fields_v315_2 as fields
from proworksim import software_live_fit_v310 as live
from proworksim import software_team_v329 as team
from proworksim import software_work_scope as scope

A, B, C, D = team.POOL


class Policy(TestCase):
    def test_roster_reaches_both_validators(self):
        state = dict(
            project_graph={"trigger": {}},
            candidates={},
            base_hash="h",
            organization_graph=dict(version=1),
            member_pool=list(team.POOL),
        )
        p = team.graph.wire(state)["tools"][0]["function"]["parameters"]["properties"]
        for key in ("members_to_activate", "members_to_retire", "reserved_worker_actions"):
            group = "resource_plan" if key == "reserved_worker_actions" else "membership_decision"
            self.assertEqual(
                p[group]["properties"][key]["items"]["enum"], list(team.World.member_pool)
            )

    def test_assignment_survives_other_members(self):
        moves = policy.PendingOwners()
        moves.applied(dict(status="CHANGE", completed=[team.graph.op("OWNER", member=B, task="x")]))
        g = dict(members={A: "live", B: "live"}, work={"x": {"owner": B}})
        moves.advance(g, A)
        back = [team.graph.op("OWNER", member=A, task="x")]
        self.assertTrue(policy.protects_turn(back, moves.waiting, {A, B}))
        self.assertFalse(policy.protects_turn(back, moves.waiting, {A}))
        self.assertFalse(policy.protects_turn([dict(back[0], task="y")], moves.waiting, {A, B}))
        moves.advance(g, B)
        self.assertFalse(policy.protects_turn(back, moves.waiting, {A, B}))

    def test_integration_is_a_duty(self):
        g = dict(roles={f"x/{A}/INTEGRATE": ["x", A, "integrate"]})
        ops = [
            team.graph.op("INTEGRATE", member=A, task="x", role="integrate"),
            team.graph.op("TURN", member=A),
        ]
        self.assertTrue(live.redundant(g, ops))
        self.assertFalse(live.redundant(g, ops + [team.graph.op("OWNER", member=B, task="y")]))
        self.assertFalse(live.redundant(g, [ops[1]]))
        self.assertFalse(live.redundant(g, [dict(ops[0], request="new")]))

    def test_no_content_only_success(self):
        w = SimpleNamespace(_patch=lambda pid: {}, org_reject=Mock(side_effect=ValueError))
        before = dict(files={"a": "x"}, entry_metadata={}, included_patch_ids=[])
        with self.assertRaises(ValueError):
            team.World._save_edit(
                w,
                A,
                None,
                3,
                before,
                dict(before, included_patch_ids=["p"]),
                operation="integrate",
                paths=[],
            )
        self.assertEqual(w.org_reject.call_args.args[1], "no_new_patch_content")

    def test_active_conflict_is_not_a_permanent_grant(self):
        text = "<<<<<<< working-copy\na\n=======\nb\n>>>>>>> incoming-patch\n"
        w = SimpleNamespace(
            dynamic=lambda: dict(
                work={"files": dict(file_scope=["a.py", "b.py"], completion=None)}, active_work={}
            ),
            _editable_packages=lambda a: ["lead"],
            signer_conflict_repair=A,
            _bundle=lambda a: (None, None, dict(files={"a.py": text})),
            _task=lambda t: dict(owner=C),
            _conflicts=lambda a: ["a.py"],
            org_reject=Mock(side_effect=ValueError),
        )
        repair = dict(path="a.py", old=text, new="c\n")
        scope.check_edit(w, A, "replace_file", repair)
        scope.check_edit(w, A, "write_file", dict(path="a.py", text="fixed"))
        for actor, tool, args in [
            (B, "replace_file", repair),
            (A, "delete_file", repair),
            (A, "replace_file", dict(repair, path="b.py")),
            (A, "replace_file", dict(repair, old="a\n")),
        ]:
            with self.assertRaises(ValueError):
                scope.check_edit(w, actor, tool, args)
        w._conflicts = lambda a: []
        with self.assertRaises(ValueError):
            scope.check_edit(w, A, "replace_file", repair)

    def test_evidence_is_not_case_count(self):
        t = dict(
            executed_case_count=4, execution_status="FAILED", diagnostic={"state": "SETUP_ERROR"}
        )
        self.assertEqual(policy.test_fact(t)["behavior"], "unconfirmed")
        self.assertFalse(team.base.source_check(t))
        self.assertTrue(team.base.source_check(dict(t, diagnostic={"state": "ASSERTION_FAILED"})))

    def test_partial_and_locked_repair(self):
        reply = dict(choices=[dict(finish_reason="length", message={"tool_calls": []})])
        self.assertEqual(fields.inspect_response(reply, {}, {}), (None, "incomplete_response", {}))
        self.assertEqual(policy.retry_tokens("organization_repair", "length"), 8192)
        self.assertEqual(policy.retry_tokens("organization_repair", "tool_calls"), 4096)
        self.assertEqual(policy.retry_tokens("organization", "length"), 4096)

    def test_access_table_is_lossless(self):
        packet = dict(
            choices={
                str(i): {"test_access": {"paths": [i % 2]}, "producer": str(i)} for i in range(4)
            }
        )
        original = deepcopy(packet["choices"])
        policy.compact_choices(packet)
        self.assertEqual(len(packet["access_table"]), 2)
        for c in packet["choices"].values():
            c["test_access"] = packet["access_table"][c.pop("access_ref")]
        self.assertEqual(packet["choices"], original)

    def test_last_turn_keeps_choice(self):
        ctx = dict(
            budget=dict(submission_decision=True, available_this_turn=0),
            workspace=dict(changed_count=1),
        )
        policy.signing_window(ctx)
        self.assertIn("submit_integration({})", ctx["next_choice"])
        self.assertEqual(ctx["budget"]["unreserved_tokens"], 0)
        ctx.update(conflicts=["a"], next_choice="resolve")
        policy.signing_window(ctx)
        self.assertEqual(ctx["next_choice"], "resolve")

    def test_evaluator_only_edits_setup(self):
        path = (
            Path(__file__).resolve().parents[1]
            / "tools/coding_comparison/verified_test_integrity.py"
        )
        spec = importlib.util.spec_from_file_location("guard", path)
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        commit = "a" * 40
        commands = [
            f"git checkout {commit} tests/existing.py tests/new.py",
            "git apply -v - <<'END'",
            "diff --git a/tests/existing.py b/tests/existing.py",
            "diff --git a/tests/new.py b/tests/new.py",
            "END",
            "run",
        ]
        self.assertEqual(len(guard.protect(commands, commit)), 2)
        self.assertIn("cat-file", commands[0])
        self.assertIn("|| exit", commands[1])
        self.assertEqual(
            commands[2:5],
            [
                "diff --git a/tests/existing.py b/tests/existing.py",
                "diff --git a/tests/new.py b/tests/new.py",
                "END",
            ],
        )
        with self.assertRaises(ValueError):
            guard.protect([f"git checkout {commit} ../a", "git apply -v - <<'END'", "END"], commit)
