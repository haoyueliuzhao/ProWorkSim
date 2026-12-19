from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from proworksim import (
    software_repair_cycle as c,
    software_coding_surface as s,
    software_candidate_history as h,
)


class RepairChecks(TestCase):
    def test_retest_needs_readable_peer_and_current_patch(self):
        p = dict(
            author="a", task_snapshots={}, source_reference=dict(object_id="x", version_id="v2")
        )
        w = SimpleNamespace(
            _artifact_current=lambda _: True,
            state={"artifacts": {"x": {}}},
            _can_read=lambda *a: a[0] == "b",
        )
        self.assertTrue(c.retest_allowed(w, "b", p))
        self.assertFalse(c.retest_allowed(w, "a", p))
        self.assertFalse(c.retest_allowed(w, "c", p))
        w._artifact_current = lambda _: False
        self.assertFalse(c.retest_allowed(w, "b", p))

    def test_structure_does_not_force_merge_or_override_regular_edits(self):
        def tree(**files):
            return dict(
                files=files, entry_metadata={p: dict(kind="file", encoding="utf-8") for p in files}
            )

        z = c.structural_paths(
            tree(a="a", b="b"),
            tree(a="2", x="left"),
            tree(a="3", b="3", x="right"),
            ["a", "b", "x"],
        )
        self.assertEqual(set(z), {"b", "x"})

        def reject(message, code, **kw):
            raise ValueError(code)

        w = SimpleNamespace(org_reject=reject, _writable=lambda p: None)
        with patch.object(c, "conflicts", return_value=("v3", z)):
            choices = [dict(path="b", side="incoming"), dict(path="x", side="local")]
            self.assertEqual(
                c.resolve_structure(w, "a", "p", dict(current="v3", choices=choices)),
                {"b": "incoming", "x": "local"},
            )
            for ver, options in [
                ("v2", choices),
                ("v3", choices[:1]),
                ("v3", choices + choices[:1]),
            ]:
                with self.assertRaisesRegex(ValueError, "stale_structure_selection"):
                    c.resolve_structure(w, "a", "p", dict(current=ver, choices=options))

    def test_pure_merge_no_republication_or_overwrite(self):
        ctx = {"next_choice": "review", "budget": dict(team_before_current_request=50000)}
        h.release_prompt(ctx, dict(kind="non_test_changes", operation="integrate"), {"fix_patch"})
        self.assertEqual(ctx["next_choice"], "review")
        self.assertEqual(
            s.normalize(None, "a", "read_file", dict(cursor="None", path="p")), {"path": "p"}
        )
        self.assertEqual(
            s.normalize(None, "a", "read_file", dict(cursor="abc", path="p"))["cursor"], "abc"
        )

    def test_priority_is_not_authority_and_does_not_repeat(self):
        a, b = c.SIGNER, "member_002"
        w = SimpleNamespace(_software=lambda: dict(patches={}), _conflicts=lambda m: [])
        rt = SimpleNamespace(roles={a: {}, b: {}})
        status = dict(
            needs_repair=True, editors={b: ["p"]}, test_only=True, failures=[], review_failures=[]
        )
        with (
            patch.object(c, "repair_state", return_value=status),
            patch.object(h, "share_state", return_value=dict(state="unchanged", version="v2")),
        ):
            choices = list(c.turns(w, rt, {a, b}, []))
            self.assertEqual([r[0] for r in choices], [b])
            c.remember(rt, dict(operation="TURN", member=b, **choices[0][1]))
            self.assertFalse(list(c.turns(w, rt, {a, b}, [])))
