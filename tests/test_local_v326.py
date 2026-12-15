"""Thinking is a decoder option, not another action or a second token debit."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import local_inference_v318 as model
import report_local_v318 as report


class Thinking(TestCase):
    def test_only_current_qwen(self):
        for version, key, enabled in [
            ("local-v324", "Q", False),
            ("local-v326", "G", False),
            ("local-v326", "Q", True),
        ]:
            with patch.object(model, "VERSION", version):
                payload = model.translate(key, dict(messages=[], max_tokens=100))
                self.assertIs(payload["chat_template_kwargs"]["enable_thinking"], enabled)
                self.assertEqual(payload.get("include_reasoning", False), enabled)

    def test_partial_reasoning_is_not_an_action(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(model, "WORK", Path(tmp)),
            patch.object(model, "VERSION", "local-v326"),
        ):
            response = dict(
                id="r",
                model=model.model("Q"),
                choices=[
                    dict(
                        finish_reason="length",
                        message=dict(role="assistant", content=None, reasoning="synthetic"),
                    )
                ],
                usage=dict(
                    prompt_tokens=12,
                    completion_tokens=7,
                    total_tokens=19,
                    completion_tokens_details=dict(reasoning_tokens=7),
                ),
            )
            m = model.Meter({"instance_id": "fixture"}, "Q-K", 20, Path(tmp))
            with patch.object(model, "request", return_value=response):
                body = m.call(
                    dict(messages=[], max_tokens=7), "worker", "member_001", Path(tmp), 12
                )
            self.assertEqual(m.tokens, 19)
            self.assertEqual(report.usage(m.calls)["reasoning_only_calls"], 1)
            self.assertEqual(report.usage(m.calls)["reasoning_tokens"], 7)
            self.assertEqual(body["choices"][0]["message"], dict(role="assistant", content=None))
            self.assertEqual(body["usage"]["completion_tokens"], 7)
            self.assertEqual(
                json.loads(next(Path(tmp).glob("*/http_response.raw")).read_text())["usage"][
                    "completion_tokens_details"
                ]["reasoning_tokens"],
                7,
            )

    def test_unreported_breakdown(self):
        calls = [
            dict(
                input_tokens=11, output_tokens=4, total_tokens=15, seconds=0, reasoning_present=True
            )
        ]
        self.assertIsNone(report.usage(calls)["reasoning_tokens"])
        self.assertEqual(report.usage(calls)["tokens"], 15)
