"""Simulate a disappearing GPU without starting services or loading any model."""

from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import queue_local_v326 as q


class Admission(TestCase):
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
