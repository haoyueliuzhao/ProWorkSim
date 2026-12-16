"""Boundaries for the post-audit repeat. No device or model needed."""

from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import local_inference_v318 as inference
import peer_trial_v326 as repeat
import queue_local_v326 as queue


class Repeat(TestCase):
    def test_capacity(self):
        self.assertEqual(queue.required_vram(81920, repeat.FRACTION), 42189)
        self.assertEqual(
            repeat.cache_capacity("GPU KV cache size: 524,288 tokens, Maximum concurrency"),
            4 * 131072,
        )
        self.assertEqual(repeat.concurrency([436906, 658958, 131072, 524287]), [3, 4, 1, 3])
        for value in ("", "GPU KV cache size: 131,071 tokens"):
            with self.assertRaises(RuntimeError):
                repeat.cache_capacity(value)

    def test_thinking_and_paths(self):
        with patch.object(inference, "VERSION", "local-" + repeat.VERSION):
            req = inference.translate("Q", dict(messages=[], max_tokens=8192))
            self.assertEqual(req["chat_template_kwargs"], {"enable_thinking": True})
            self.assertTrue(req["include_reasoning"])
        self.assertNotEqual(queue.WORK.resolve(), repeat.WORK.resolve())
        self.assertEqual(repeat.WORK.parent, queue.ROOT / "runs")
