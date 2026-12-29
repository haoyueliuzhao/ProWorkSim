"""The live v371 dispatch chain should use the same memory tiers as model loading."""

from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
from native_v371 import ART, r, verify_scheduler_update  # noqa: E402


class GPUAdmission(TestCase):
    def test_vram_only(self):
        raw = (
            "0, 33279, 81920\n1, 33280, 40960\n2, 58000, 81920\n"
            "3, 62000, 81920\n4, N/A, 81920\n5, 64000, 81920\n"
        )
        with (
            patch("native_v347.reserved", return_value={5}),
            patch("subprocess.check_output", return_value=raw) as probe,
        ):
            self.assertEqual(r.admit({}), [3, 2, 1])
            self.assertEqual(r.admit({0: {"card": 3}}), [2, 1])
            self.assertNotIn("utilization", str(probe.call_args))

    def test_g1_frozen(self):
        files = {k: r.digest(r.CODE / k) for k in r.read(ART / "g1.json")["files"]}
        verify_scheduler_update(files)
        files["tools/coding_comparison/native_v347.py"] = "unexpected"
        with self.assertRaises(ValueError):
            verify_scheduler_update(files)
