"""CPU checks for the joint GPU cap and immutable same-task assignment."""

from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import native_v347 as run  # noqa: E402


class Admission(TestCase):
    def test_uses_released_capacity_but_never_an_active_v345_card(self):
        busy = {0: {"card": 2}, 1: {"card": 4}}
        free = {k: (48000 + k, 81920) for k in range(8)}
        with (
            patch.object(run, "devices", return_value=free),
            patch.object(run, "reserved", return_value={7}) as other,
        ):
            self.assertEqual(run.admission(busy), [6])
            other.return_value = set()
            self.assertEqual(run.admission(busy), [7, 6])

    def test_cache_does_not_shortcut_context(self):
        self.assertIsNone(run.tier(33279))
        self.assertEqual([run.tier(v)[1] for v in (33280, 38093, 42189)], [4608, 9216, 13312])
        with self.assertRaises(RuntimeError):
            run.pilot.resources.cache_capacity("GPU KV cache size: 131,071 tokens")
        self.assertEqual(run.pilot.resources.concurrency([131072, 268000, 414290]), [1, 2, 3])

    def test_preflight_has_no_samples_and_same_tasks(self):
        root = run.PRIMARY
        before = run.read(root / "preflight/protocol.json")
        final = run.read(root / "protocol.json")
        self.assertEqual(before["jobs"], final["jobs"])
        self.assertEqual(len(set(map(tuple, final["jobs"]))), 30)
        self.assertNotIn('"event": "generate"', (root / "preflight/progress.jsonl").read_text())
        for name in final["tasks"]:
            self.assertEqual({a for task, a in final["jobs"] if task == name}, set("SKO"))
