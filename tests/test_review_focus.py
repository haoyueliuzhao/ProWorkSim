"""Version matching, bounded prompts and advisory (never mandatory) review."""

import json
from unittest import TestCase
from test_native_v3562 import timeline
from proworksim_coding import structured as s
from proworksim_coding.review_focus import assessment, checks, report_basis, receipt_kind


class Focus(TestCase):
    def setUp(self):
        t = self.t = timeline()
        t.task.update(
            sfd="D",
            four_views=True,
            structured=True,
            issue="issue",
            owner_feedback=True,
            work_gap=True,
        )
        s.base.opening(t)

    def receipt(self, before="failed", after="passed", member="B", tree="v1", **extra):
        fields = dict(
            method="compare",
            tests=3,
            invocation="target",
            reference=dict(tree="base", invocation="target", status=before, tests=3),
        )
        fields.update(extra)
        self.t.emit("check_result", member, tree=tree, status=after, **fields)
        return self.t.events[-1]

    def test_levels(self):
        for event, expected in [
            (self.receipt(), "fail_to_pass"),
            (self.receipt("passed", "failed"), "pass_to_fail"),
            (self.receipt("passed"), "same_status"),
            (self.receipt(reference=None), "single_run"),
            (self.receipt(invocation="wrong"), "single_run"),
            (self.receipt(tree="old"), "other_version"),
            (self.receipt(tests=0), "uncounted"),
            (self.receipt(after="not_run"), "uncounted"),
        ]:
            self.assertEqual(receipt_kind(event, "base", "v1"), expected)

    def test_claim_does_not_inherit_later_checks(self):
        t = self.t
        t.emit("send", "B", "A", tree="base")
        n = len(t.events)
        self.receipt()
        basis = report_basis(t.events, "base", "v1", n)
        self.assertIsNone(basis["peer_candidate_check_before_report"])
        self.assertFalse(basis["sender_on_current_tree"])
        t.emit("send", "B", "A", tree="v1")
        basis = report_basis(t.events, "base", "v1", len(t.events))
        self.assertEqual(basis["peer_candidate_check_before_report"]["kind"], "fail_to_pass")
        self.assertEqual(basis["claim_verified_by_receipt"], "unknown")

    def test_same_observation_new_package_is_not_incremental(self):
        t = self.t
        self.receipt()
        for k in (1, 2):
            n = t.emit("partner_decision", "OSA", "B", arguments=dict(objective=f"Rephrase {k}"))
            t.emit("partner_reassigned", "OSA", "B", source=n, status="scheduled")
            self.receipt(package="new" + str(k))
        state = assessment(t.events, "base", "v1")
        self.assertEqual(state["cue"], "reconsider_repetition")
        self.assertEqual(state["peer_checks"]["distinct"], 1)
        self.assertEqual(state["peer_checks"]["repeats"], 2)
        self.receipt(invocation="different")
        self.assertEqual(
            assessment(t.events, "base", "v1")[
                "reassignments_without_subsequent_distinct_peer_check"
            ],
            0,
        )
        t.emit("produced", "A", tree="v2")
        self.assertEqual(assessment(t.events, "base", "v2")["cue"], "no_counted_peer_check")

    def test_regression_independent_of_peer(self):
        self.receipt("passed", "failed", member="A")
        self.assertEqual(
            assessment(self.t.events, "base", "v1")["cue"], "inspect_possible_regression"
        )
        self.receipt("passed", member="A")
        self.assertFalse(checks(self.t.events, "base", "v1", "A")["possible_regression"])

    def test_challenge_scope(self):
        t = self.t
        t.current["A"] = "v1"
        t.send(
            dict(
                author="A",
                recipient="B",
                id="F1",
                tree="v1",
                sent_at=0,
                message="claim",
                digest="blob",
            )
        )
        state = {}
        self.assertEqual(s.worker_state(t, "B", state, []), s.FIRST)
        self.assertNotIn("candidate_review", state)
        t.emit("independent_inspection", "B")
        self.assertEqual(s.worker_state(t, "B", state, []), s.CHALLENGE)
        self.assertEqual(state["candidate_review"]["finding"], "F1")
        self.assertFalse(state["candidate_review"]["already_local"])
        t.plan["work"]["B"].update(inputs=["issue"])
        self.assertEqual(s.worker_state(t, "B", {}, []), s.PARTNER)
        t.plan["work"]["B"].update(candidate="F1", tree="v1", inputs=["issue", "F1"])
        t.current["A"] = "v2"
        stale = {}
        self.assertEqual(s.worker_state(t, "B", stale, []), s.PARTNER)
        self.assertNotIn("candidate_review", stale)

    def test_removing_expired_candidate_drops_old_binding(self):
        spec = dict(tree="old", candidate="F1", verification="candidate")
        s.bind(self.t, spec, ["issue"], {"issue": dict(kind="issue")})
        self.assertNotIn("tree", spec)
        self.assertNotIn("candidate", spec)
        self.assertEqual(spec["inputs"], ["issue"])

    def test_revision_carries_intent(self):
        t = self.t
        t.current["A"] = "v1"
        t.send(
            dict(
                author="A",
                recipient="B",
                id="F1",
                tree="v1",
                sent_at=0,
                message="claim",
                digest="blob",
            )
        )
        t.emit("independent_inspection", "B")
        wire, menu, pre = s.state_for(t, {}, 3000000)
        t.emit("decision_window", "controller", "B", keys=[])
        args = (
            menu["REVISE"][1]
            .model_validate(
                dict(
                    objective="What breaks?",
                    expected_output="Evidence",
                    requirement_refs=["R1"],
                    input_refs=["F1"],
                    deliver_to="A",
                    verification="candidate",
                )
            )
            .model_dump(exclude_none=True)
        )
        spec = s.revision(t, "REVISE", args, pre, 3000000)
        self.assertEqual(spec["verification"], "candidate")
        self.assertEqual(spec["tree"], "v1")

    def test_privacy_and_menu(self):
        t = self.t
        t.emit("independent_inspection", "B")
        self.receipt(tree="private-tree", test_target="private-path")
        wire, menu, _ = s.state_for(t, {}, 3000000)
        self.assertNotIn("private-path", json.dumps(wire))
        self.assertNotIn("private-tree", json.dumps(wire))
        self.assertIn("KEEP", menu)
        self.assertIn("END", menu)
