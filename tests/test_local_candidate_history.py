from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from proworksim import software_candidate_history as v
from proworksim import software_team_v329 as team
from proworksim import software_team_v328_3 as feedback
from proworksim import software_work_scope as scope
from test_local_v328_1 import receipt


class Contract(TestCase):
    def test_changed_assertion_stays_open_until_original_behavior_passes(self):
        base = dict(
            files={"tests/test_f.py": "assert old", "product.py": "orig"}, entry_metadata={}
        )
        changed = deepcopy(base)
        changed["files"]["tests/test_f.py"] = "assert not old"
        orig = v.test_basis(base, base, [])
        before = dict(receipt(1, "a", "v1", "bad"), test_basis=orig)
        after = dict(
            receipt(2, "a", "v2", "wrong", True), test_basis=v.test_basis(changed, base, [])
        )
        journals = {
            "1": {"failed": {"node": {}}},
            "2": {"passed": ["node"]},
            "3": {"passed": ["node"]},
        }
        result = feedback.evidence([before, after], journals, "a", after)
        self.assertIn("test_change", result["risks"][0])
        changed["files"].update({"product.py": "fixed", "tests/test_f.py": "assert old"})
        final = dict(receipt(3, "a", "v3", "new", True), test_basis=v.test_basis(changed, base, []))
        self.assertEqual(final["test_basis"], orig)
        self.assertFalse(feedback.evidence([before, after, final], journals, "a", final)["risks"])

    def test_no_object_as_file_grant(self):
        for path in ("obj-" + "a" * 24, "obj-" + "a" * 24 + "/v2"):
            self.assertIn("Workspace IDs", scope.scope_conflict(None, "task", "b", [path]))
        tree = dict(files={}, entry_metadata={})
        w = SimpleNamespace(
            dynamic=lambda: dict(work=dict(x=dict(children=[], completion=None)), modes={}),
            _task=lambda task: dict(owner="a"),
            available_workers=lambda: {"a", "b"},
            _dependency_gaps=lambda *a: [],
            _software=lambda: dict(
                tasks={}, case=dict(file_policy=dict(readonly_paths=[], readonly_prefixes=[]))
            ),
            _bundle=lambda actor: (None, None, tree),
        )
        self.assertIsNone(scope.scope_conflict(w, "x", "b", ["src/new.py"]))

    def test_resolution_preserves_unrelated_text(self):
        body = "prefix\n<<<<<<< working-copy\nlocal\n||||||| frozen-base\nold\n=======\nincoming\n>>>>>>> incoming-patch\ntail\n"
        for side in ["local", "incoming"]:
            self.assertEqual(v.resolve_text(body * 2, side), ("prefix\n" + side + "\ntail\n") * 2)
        for text in (
            "nothing",
            body.split(">>>>>>>")[0],
            body.replace("||||||| frozen-base\n", ""),
        ):
            with self.assertRaises(ValueError):
                v.resolve_text(text, "local")

    def test_no_unscoped_restore_or_peer_checkout(self):
        obj = {"artifact_id": "mine"}
        here = {"object_id": "mine", "version_id": "v3"}
        then = dict(here, version_id="v2")
        prior = dict(files={"f": "first"}, entry_metadata={}, included_patch_ids=[])
        now = dict(prior, files={"f": "second"})

        def bundle(actor, reference=None, **kw):
            if reference:
                self.assertEqual(reference, then)
                return obj, "v2", prior
            return obj, "v3", now

        def reject(message, code, **k):
            raise ValueError(code)

        w = SimpleNamespace(
            _bundle=bundle,
            _conflicts=lambda a: [],
            org_reject=reject,
            _editable_packages=lambda a: [],
            dynamic=lambda: dict(active_work={}),
            state={
                "software_events": [
                    dict(
                        actor_id="a",
                        kind="edit",
                        operation="write",
                        source_reference=then,
                        after_sha256=v.digest(v.json_bytes(prior)),
                    ),
                    dict(
                        actor_id="a",
                        kind="edit",
                        operation="write",
                        source_reference=here,
                        previous_reference=then,
                    ),
                ]
            },
        )
        self.assertTrue(v.recover(w, "a", "v3", "v2", "compare")["preview_only"])
        for args, reason in [
            (("v3", "v2", "restore"), "dynamic_work_context_required"),
            (("v1", "v2", "restore"), "stale_candidate"),
            (("v3", "v1", "compare"), "unknown_candidate"),
            (("v3", "v2", "undo_merge"), "not_conflict_parent"),
        ]:
            with self.assertRaisesRegex(ValueError, reason):
                v.recover(w, "a", *args)
        with self.assertRaisesRegex(ValueError, "unknown_candidate"):
            v.recover(w, "b", "v3", "v2", "compare")
        with self.assertRaisesRegex(ValueError, "not_recorded_conflict"):
            v.resolve(w, "a", "v3", "f", "local")
        now["included_patch_ids"] = ["patch-1"]
        with self.assertRaisesRegex(ValueError, "candidate_lineage_changed"):
            v.recover(w, "a", "v3", "v2", "restore")

    def test_exact_version_targets(self):
        choices = {
            "a": dict(
                verification_targets=[dict(target=x) for x in ("obj1/v1", "obj1/v3", "obj2/v3")]
            )
        }
        v.annotate_menu(
            dict(choices=choices), dict(signer_source=dict(object_id="obj1", version_id="v3"))
        )
        self.assertEqual(
            [t["purpose"] for t in choices["a"]["verification_targets"]],
            ["baseline_only", "signer_candidate", "other_version"],
        )

    def test_turn_is_limited_and_test_only_is_not_product(self):
        a, b = team.A, team.B
        row = dict(
            source=dict(object_id="priv", version_id="v10"),
            kind="non_test_changes",
            operation="write",
        )
        w = SimpleNamespace(
            audit_state=lambda: dict(candidate_history={b: [row]}),
            _conflicts=lambda m: [],
            organization_active_members=lambda: {a, b},
            _software=lambda: dict(patches={}),
            protocol=lambda: dict(terminal=None),
        )
        rt = SimpleNamespace(
            prepared=SimpleNamespace(world=w),
            waiting={},
            roles={a: {}, b: {}},
            stopped=set(),
            work_ended=set(),
        )
        budget = dict(
            available_tokens=3 * v.CALL_BOUND, remaining_attempts=3, remaining_decisions=3
        )
        pick = team.CandidateRuntime._release
        self.assertEqual(pick(rt, budget), b)
        self.assertIsNone(pick(rt, dict(budget, remaining_attempts=2)))
        self.assertIsNone(pick(rt, dict(budget, available_tokens=v.CALL_BOUND)))
        rt.roles[b]["release_offered"] = "v10"
        self.assertIsNone(pick(rt, budget))
        row["source"]["version_id"] = "v11"
        self.assertEqual(pick(rt, budget), b)
        row["kind"] = "test_only"
        self.assertIsNone(pick(rt, budget))
        self.assertNotIn("priv", str(v.share_state(w, b)))
