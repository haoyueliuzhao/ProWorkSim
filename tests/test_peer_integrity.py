from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from proworksim import software_peer_integrity as p

A, B = "member_001", "member_002"
REF = {"object_id": "own", "version_id": "v2"}


class Versions(TestCase):
    def setUp(self):
        self.local = {
            "files": {"a": "first"},
            "entry_metadata": {"a": {"encoding": "utf-8"}},
            "included_patch_ids": ["p"],
        }
        self.root = {"object_id": "root", "version_id": "v1"}
        self.old = dict(
            author=B,
            base_reference=self.root,
            source_reference=dict(object_id="peer", version_id="v2"),
            source_sha256="old",
            **{
                k + "_sha256": p.digest(p.json_bytes(self.local[k]))
                for k in ("files", "entry_metadata")
            },
        )
        self.new = dict(
            self.old, source_reference=dict(object_id="peer", version_id="v4"), source_sha256="new"
        )
        mid = dict(object_id="peer", version_id="v3")
        self.events = [
            dict(
                actor_id=B,
                kind="edit",
                source_reference=dst,
                previous_reference=src,
                after_sha256=end,
                before_sha256=start,
            )
            for src, dst, start, end in [
                (self.old["source_reference"], mid, "old", "middle"),
                (mid, self.new["source_reference"], "middle", "new"),
            ]
        ]

    def test_only_intact_chain(self):
        def choose():
            return p.update_base(self.events, {"p": self.old}, self.local, self.new)

        self.assertEqual(choose(), self.old["source_reference"])
        self.events[0]["after_sha256"] = "bad"
        self.assertEqual(choose(), self.root)
        self.events.clear()
        self.assertEqual(choose(), self.root)

    def test_distinct_author_or_workspace(self):
        for fields in [dict(author=A), dict(source_reference=REF), dict(base_reference=REF)]:
            self.assertFalse(p.descends(self.events, self.old, dict(self.new, **fields)))

    def test_local_change_or_mode_change(self):
        for attr in ("files", "entry_metadata"):
            copy = deepcopy(self.local)
            copy[attr]["a"] = "modified"
            self.assertEqual(p.update_base(self.events, {"p": self.old}, copy, self.new), self.root)

    def test_reject_downgrade(self):
        with self.assertRaises(p.ToolRejection) as error:
            p.update_base(self.events, {"p": self.new}, self.local, self.old)
        self.assertEqual(error.exception.rejection["code"], "superseded_patch")

    def test_markers_are_scoped(self):
        marker = "<<<<<<< working-copy\n"
        self.local["files"]["a"] = marker
        changed = deepcopy(self.local)
        recorded = [dict(actor=A, paths=["a"], reported_count=1)]

        def paths(actor=A):
            return p.unresolved(actor, recorded, self.events, changed, self.local, {})

        self.assertEqual(paths(), [])
        changed["files"]["a"] += ">>>>>>> incoming-patch\n"
        self.assertEqual(paths(), ["a"])
        self.assertEqual(paths(B), [])
        self.events.append(dict(kind="edit", actor_id=A, operation="rename", paths=["a", "b"]))
        for k in ("files", "entry_metadata"):
            changed[k]["b"] = changed[k].pop("a")
        self.assertEqual(paths(), ["b"])
        changed["files"]["b"] = "resolved\n"
        self.assertEqual(paths(), [])


class Evidence(TestCase):
    def setUp(self):
        self.receipt = dict(
            test_sequence=4, source_reference=REF, execution_status="FAILED", executed_case_count=1
        )

    def test_failure_site_does_not_prove_requirement(self):
        for kind, expected in [
            ("AttributeError", "TEST_CODE_ERROR"),
            ("AssertionError", "ASSERTION_FAILED"),
        ]:
            rec = dict(
                self.receipt,
                named_failures=[
                    dict(node="tests/a.py::test_x", exception=kind, project_site="tests/a.py:20")
                ],
            )
            row = p.check_status(rec, REF)
            self.assertEqual(row["stage"], expected)
            self.assertEqual(row["linked_failed_requirements"], [])
            self.assertFalse(p.check_status(rec, dict(REF, object_id="peer"))["current"])

    def test_collection_and_green_scope(self):
        for n, errors, status, stage in [
            (0, 0, "FAILED", "ZERO_CASES"),
            (0, 1, "FAILED", "COLLECTION_OR_SETUP"),
            (1, 0, "PASSED", "PASS_SCOPE_ONLY"),
            (None, 0, "FAILED", "NO_COUNT"),
        ]:
            t = dict(
                self.receipt,
                executed_case_count=n,
                execution_status=status,
                observed=dict(counts=dict(errors=errors)),
            )
            self.assertEqual(p.check_status(t, REF)["stage"], stage)

    def test_zero_case_and_failed_note_not_premature_evidence(self):
        state = {}
        p.remember(state, 1, dict(decision=dict(action="work_note"), response=dict(ok=False)), {})
        self.assertFalse(state)
        r = dict(self.receipt, executed_case_count=0)
        p.remember(
            state,
            2,
            dict(
                decision=dict(action="run_tests"),
                response=dict(ok=True, result=dict(versioned_test=r)),
            ),
            {},
        )
        self.assertNotIn("first_executed_test", state)
        p.remember(
            state,
            3,
            dict(
                decision=dict(action="work_note", arguments=dict(key="peer_skip", text="secret")),
                response=dict(ok=True),
            ),
            dict(patch="patch-4"),
        )
        self.assertFalse(state["first_note"]["prior_to_exchange"])
        self.assertEqual(state["reported_response"]["kind"], "peer_skip")
        self.assertNotIn("secret", str(state))

    def test_private_state_and_unverified_message(self):
        w = SimpleNamespace(
            state=dict(
                software_events=[dict(kind="work_message", actor_id=B, recipient=A, sequence=8)]
            ),
            _conflicts=lambda actor: [],
        )
        rt = SimpleNamespace(
            roles={A: {}, B: dict(peer_sequence=dict(private=True))}, peer_signals={}
        )
        body = dict(
            decision_context=dict(
                workspace=dict(available=[], version=REF), verification_review={}
            ),
            task_context=dict(
                evidence_view=dict(delivered_peer_references=[dict(cited_checks=[])])
            ),
        )
        p.enrich(body, A, w, rt, [self.receipt], True)
        self.assertEqual(rt.peer_signals[A], dict(addressed_message=8))
        self.assertNotIn("private", str(body))
        self.assertIn("Unverified claim", str(body))
        self.assertIn("FAILURE_UNATTRIBUTED", str(body))
        ws = body["decision_context"]["workspace"]
        ws.update(paths=["a.py"], available=[dict(author=B, id="patch-3", paths=["a.py", "b.py"])])
        p.enrich(body, A, w, rt, [], True)
        self.assertEqual(
            body["decision_context"]["overlapping_changes"]["patches"],
            [dict(patch="patch-3", paths=["a.py"])],
        )
