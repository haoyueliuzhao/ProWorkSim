"""CPU regression checks for the local-only model boundary."""

import json
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import local_inference_v318 as model
import report_local_v318 as report


class LocalAdapters(TestCase):
    def test_cross_roles(self):
        for group in ("G-G", "Q-Q", "Q-G", "G-Q"):
            self.assertEqual(model.role_model(group, "opening"), group[0])
            self.assertEqual(model.role_model(group, "osa"), group[0])
            self.assertEqual(model.role_model(group, "worker"), group[-1])
            self.assertEqual(model.role_model(group, "condenser"), group[-1])
        for group in ("G-K", "Q-K", "G-S", "Q-S"):
            with self.assertRaises(ValueError):
                model.role_model(group, "osa")
        with self.assertRaises(ValueError):
            model.role_model("Q-G", "other")

    def test_payload(self):
        req = dict(
            model="ignored",
            api_key="ignored",
            messages=[dict(role="user", content="demo")],
            tools=[dict(type="function", function=dict(name="read_file"))],
            max_tokens=32768,
        )
        out = model.translate("Q", req)
        self.assertEqual(out["model"], model.MODELS["Q"]["repo"])
        self.assertNotIn("api_key", out)
        self.assertFalse(out["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(out["max_tokens"], 8192)
        self.assertEqual(out["tools"], req["tools"])
        self.assertEqual(model.translate("G", dict(req, max_tokens=2048))["max_tokens"], 2048)

    def test_no_remote_fallback(self):
        with patch.object(model.socket, "socket", side_effect=FileNotFoundError) as sock:
            with self.assertRaises(FileNotFoundError):
                model.request("Q", "/v1/models")
            sock.assert_called_once_with(model.socket.AF_UNIX, model.socket.SOCK_STREAM)
        with self.assertRaises(ValueError):
            model.request("G", "https://example.org")

    def test_usage(self):
        doc = dict(
            id="test",
            model="G",
            usage=dict(
                prompt_tokens=40,
                completion_tokens=6,
                total_tokens=46,
                prompt_tokens_details=dict(cached_tokens=31),
            ),
        )
        a = model.normalized(doc)
        self.assertEqual(a["cache_miss_tokens"], 9)
        self.assertEqual(report.usage([dict(a, seconds=1)] * 2)["tokens"], 92)
        doc["usage"]["total_tokens"] += 31
        with self.assertRaises(ValueError):
            model.normalized(doc)

    def test_reservation(self):
        m = model.Meter(dict(instance_id="test"), "Q-G", 110, None)
        with patch.object(model, "request") as call:
            with self.assertRaises(ValueError):
                m.call(dict(messages=[], max_tokens=80), "worker", "member_001", None, 31)
            call.assert_not_called()

    def test_sealed_panel(self):
        p = json.loads((report.ART / "protocol.json").read_bytes())
        self.assertEqual(
            len({x["instance_id"] for x in p["rows"] if x["benchmark"] == "Verified"}), 12
        )
        self.assertEqual([a for pair in p["stages"] for a in pair], list(model.ROUTES))
        self.assertEqual(p["team_tokens"], 5000000)
        self.assertEqual(p["context"], model.WINDOW)
        self.assertEqual(p["max_output"], model.OUTPUT)

    def test_grader_receives_readable_copy_only(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock
        import tarfile
        from score_transport_local_v318 import copy_readable

        with TemporaryDirectory() as d:
            original = Path(d) / "patch.diff"
            original.write_bytes(b"raw patch\n")
            original.chmod(0o600)
            client = Mock()
            copy_readable(client, original, Path("/tmp/patch.diff"))
            folder, data = client.put_archive.call_args.args
            self.assertEqual(folder, "/tmp")
            with tarfile.open(fileobj=BytesIO(data)) as tar:
                self.assertEqual(tar.getnames(), ["patch.diff"])
                self.assertEqual(tar.getmember("patch.diff").mode, 0o644)
                self.assertEqual(tar.extractfile("patch.diff").read(), original.read_bytes())
            self.assertEqual(original.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(ValueError):
                copy_readable(client, original, Path("/other"))
