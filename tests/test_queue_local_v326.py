"""Simulate a disappearing GPU without starting services or loading any model."""

from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import queue_local_v326 as q


class Admission(TestCase):
    def test_memory_margin_and_order(self):
        self.assertEqual(q.required_vram(81920), 53658)
        rows = "0, 53657, 81920\n1, 53658, 81920\n2, 77118, 81920\n3, N/A, 81920"
        self.assertEqual(q.eligible_devices(rows), [2, 1])

    def test_no_process_or_utilization_gate(self):
        with (
            patch.object(
                q.subprocess,
                "check_output",
                return_value="".join(f"{i}, {70000 + i}, 81920\n" for i in range(8)),
            ) as query,
            patch.object(q, "host_ok", return_value=True),
            patch.object(q, "GEN") as gen,
            patch.object(q, "WORK") as work,
        ):
            (gen / "PAUSE").exists.return_value = False
            (work / "events.jsonl").exists.return_value = False
            self.assertEqual(q.wait_for_cards(shared=True), [7, 6, 5, 4])
            query.assert_called_once()
            self.assertEqual(
                query.call_args.args[0][1], "--query-gpu=index,memory.free,memory.total"
            )

    def test_default_still_requires_three_unoccupied_samples(self):
        with (
            patch.object(q, "idle_sample", side_effect=[{1, 2}, {2}, {1, 2}]) as sample,
            patch.object(q, "host_ok", return_value=True),
            patch.object(q, "phase"),
            patch.object(q.time, "sleep"),
            patch.object(q, "GEN") as gen,
            patch.object(q, "WORK") as work,
        ):
            (gen / "PAUSE").exists.return_value = False
            (work / "events.jsonl").exists.return_value = False
            self.assertEqual(q.wait_for_cards(), [2])
            self.assertEqual(sample.call_count, 3)
        self.assertEqual(
            q.idle("1, uid1, 80000, 81920, 0\n2, uid2, 80000, 81920, 92", "uid1"), set()
        )

    def test_lost_slot_reenters_wait(self):
        with (
            patch.object(q, "wait_for_cards", side_effect=[[4], []]) as wait,
            patch.object(q, "sample", return_value=set()),
            patch.object(q, "host_ok", return_value=True),
            patch.object(q, "unit_start") as start,
            patch.object(q.subprocess, "run"),
            patch.object(q, "GEN") as gen,
            patch.object(q, "phase") as log,
            patch.object(q.time, "sleep"),
        ):
            gen.glob.return_value = []
            (gen / "PAUSE").exists.return_value = False
            q.main()
            self.assertEqual(wait.call_count, 2)
            start.assert_not_called()
            log.assert_any_call("capacity_changed_before_launch", candidates=[4])

    def test_hard_error_is_not_retried(self):
        with (
            patch.object(q, "sample", return_value={6}),
            patch.object(q, "host_ok", return_value=True),
            patch.object(q, "phase"),
            patch.object(q, "GEN") as gen,
            patch.object(q, "unit_start", side_effect=RuntimeError("launch failed")) as start,
        ):
            (gen / "PAUSE").exists.return_value = False
            with self.assertRaisesRegex(RuntimeError, "launch failed"):
                q.run_if_available([5, 6])
            self.assertEqual(start.call_count, 1)
            self.assertEqual(start.call_args.args[0], "proworksim-v326-q0.service")
