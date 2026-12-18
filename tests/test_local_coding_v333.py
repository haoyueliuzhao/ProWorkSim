"""Negative controls for the live coding contract, with no repository or network writes."""

from collections import OrderedDict, Counter
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from proworksim import software_coding_world as session
from proworksim import software_coding_surface as surface
from proworksim import software_coding_work as work
from proworksim.software_coding_catalog import Catalog
from proworksim.software_coding_observation import readiness

A, B = session.POOL[:2]


class Publications(TestCase):
    def setUp(self):
        self.raw = dict(
            active_work={B: "up"}, work={"up": dict(scope=["R1"], authors=[B], completion=None)}
        )
        self.task = dict(owner=B, revision=3, dependency_revisions={}, depends_on=[])
        self.identity = dict(
            source_reference=dict(object_id="src", version_id="v3"),
            files_sha256="hash",
            entry_metadata_sha256="mode",
        )
        self.patch = dict(
            author=B,
            source_reference=self.identity["source_reference"],
            task_snapshots={},
            changed_paths=["x", "deleted"],
        )
        self.src = dict(
            files={"x": "new"}, entry_metadata={"x": {"mode": "100644"}}, included_patch_ids=[]
        )
        self.local = deepcopy(self.src)
        self.local["included_patch_ids"].append("p")
        self.w = SimpleNamespace(
            dynamic=lambda: self.raw,
            _task=lambda tid: self.task,
            epoch=lambda tid: 1,
            _software=lambda: dict(patches={"p": self.patch}),
            _patch=lambda pid: self.patch,
            org_patch_identity=lambda pid: deepcopy(self.identity),
            _bundle=lambda actor, patch_id=None: (None, None, self.src if patch_id else self.local),
        )
        self.completion = dict(patch_id="p", author=B, identity=deepcopy(self.identity))
        work.published(self.w, B, "p")

    def test_only_exact_source_and_scope_reusable(self):
        lookup = work.current_publication
        before = deepcopy(self.patch)
        self.assertEqual(lookup(self.w, B, "up", self.identity), "p")
        self.assertIsNone(lookup(self.w, A, "up", self.identity))
        for key in ("source_reference", "files_sha256", "entry_metadata_sha256"):
            self.assertIsNone(lookup(self.w, B, "up", dict(self.identity, **{key: "other"})))
        for data in [dict(owner=A), dict(revision=4), dict(dependency_revisions={"prior": 1})]:
            with patch.dict(self.task, data):
                self.assertIsNone(lookup(self.w, B, "up", self.identity))
        with patch.object(self.w, "epoch", return_value=2):
            self.assertIsNone(lookup(self.w, B, "up", self.identity))
        for data in [dict(scope=["R2"]), dict(file_scope=["other.py"])]:
            with patch.dict(self.raw["work"]["up"], data):
                self.assertIsNone(lookup(self.w, B, "up", self.identity))
        self.assertEqual(before, self.patch)

    def test_unrelated_edits_allowed_but_coincidence_or_rollback_not_adoption(self):
        self.local["files"]["unrelated"] = "other"
        self.assertTrue(work.retained(self.w, A, self.completion))
        for field, value in [
            ("included_patch_ids", []),
            ("files", {"x": "old"}),
            ("files", {"x": "new", "deleted": "restored"}),
            ("entry_metadata", {"x": {"mode": "100755"}}),
        ]:
            with patch.dict(self.local, {field: value}):
                self.assertFalse(work.retained(self.w, A, self.completion))
        self.assertFalse(work.retained(self.w, A, dict(self.completion, author=A)))

    def test_cannot_confirm_explicitly_with_old_unbound_source(self):
        w = self.w
        w._owned_leaf = lambda *a: self.raw["work"]["up"]
        w._completed_file_contributions = lambda *a: []
        w._require_ready = Mock()
        w._conflicts = Mock(return_value=[])
        w._fresh_test = Mock(return_value={"sequence": 4})
        w.org_current_identity = Mock(return_value=self.identity)
        w.org_reject = Mock(side_effect=ValueError)
        self.task["revision"] += 1
        with self.assertRaises(ValueError):
            work.complete(w, B, "project", "up", "p")
        self.assertIsNone(self.raw["work"]["up"]["completion"])


class CodingBoundary(TestCase):
    def test_catalog_detached_and_private_actions_do_not_reach_world(self):
        for dynamic in (True, False):
            catalog = Catalog(session.POOL, dynamic)
            wire = catalog.wire()
            self.assertEqual({x["function"]["name"] for x in wire}, surface.worker_tools(dynamic))
            self.assertEqual(surface.REQUEST in catalog.world, dynamic)
            self.assertFalse(
                {
                    "offer_transfer",
                    "assign_work",
                    "staff_done",
                    "work_note",
                    "org_review_patch",
                    "delivery_checklist",
                }
                & catalog.world.keys()
            )
            wire[0]["function"]["parameters"]["properties"].clear()
            self.assertIn("cursor", catalog.wire()[0]["function"]["parameters"]["properties"])
            self.assertIn("cursor", catalog.world["list_files"]["parameters"]["properties"])

    def test_executor_obeys_catalog_constraints_including_bounds(self):
        catalog = Catalog(session.POOL, True)
        world = SimpleNamespace(org_reject=Mock(side_effect=ValueError))
        for tool, args in [
            ("dynamic_status", dict(view="package")),
            ("dynamic_status", dict(view="organization", limit=33)),
            ("request_organization", dict(blocker="x" * 2401)),
            ("fix_patch", dict(task_ids=["a", "a"], message="bad")),
            ("offer_transfer", {}),
        ]:
            with self.subTest(tool=tool), self.assertRaises(ValueError):
                catalog.validate(world, tool, args)
        catalog.validate(world, "dynamic_status", dict(task_id="p"))
        catalog.validate(world, "submit_integration", {})

    def test_finish_is_for_the_signer_and_respects_conflicts(self):
        w = SimpleNamespace(
            protocol=lambda: dict(terminal=None),
            completion_contract="coding",
            final_validation=lambda actor: {},
            candidate_summary=lambda actor: dict(changed_paths=["a"], recorded_conflicts=[]),
        )
        self.assertTrue(readiness(w, A)["ready_to_submit"])
        self.assertFalse(readiness(w, B)["explicit_submission_available"])
        w.candidate_summary = lambda actor: dict(changed_paths=["a"], recorded_conflicts=["a"])
        self.assertFalse(readiness(w, A)["explicit_submission_available"])
        w.protocol = lambda: dict(terminal="DELIVERED")
        self.assertFalse(readiness(w, A)["explicit_submission_available"])

    def test_digest_cache_checks_access_before_hit(self):
        obj = dict(artifact_id="o", versions={"v": {"sha256": "1"}})
        w = object.__new__(session.World)
        w._object = Mock(return_value=(obj, "v"))
        w.store = Mock()
        w._version_identity_cache = OrderedDict()
        w._version_identity_metrics = Counter()
        with (
            patch.object(session, "_identity", return_value="file"),
            patch.object(
                session.live.World,
                "org_current_identity",
                return_value={
                    "key": ["raw"],
                    "source_reference": dict(object_id="o", version_id="v"),
                },
            ) as physical,
        ):
            w.org_current_identity(A)["key"].clear()
            self.assertEqual(w.org_current_identity(A)["key"], ["raw"])
            physical.assert_called_once()
            obj["versions"]["v"]["sha256"] = "2"
            w.org_current_identity(A)
            self.assertEqual(physical.call_count, 2)
            w._object.side_effect = ValueError("access revoked")
            with self.assertRaises(ValueError):
                w.org_current_identity(A)
