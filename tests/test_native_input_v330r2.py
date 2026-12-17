"""Local transport controls. Use neither a model nor the shared Docker interface."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
from native_input_v330r2 import before_input, transfer


class NativeInput(TestCase):
    def test_private_task_written_by_container_user(self):
        with TemporaryDirectory() as tmp:
            task = Path(tmp) / "task.json"
            data = '{"problem_statement":"Example: 中文"}'.encode()
            task.write_bytes(data)
            task.chmod(0o600)
            docker = Mock()
            send = transfer(docker)
            send("cp", task, "pws-b25-example:/tmp/pws/task.json")
            docker.assert_called_once_with(
                "exec",
                "-i",
                "pws-b25-example",
                "sh",
                "-c",
                "umask 077; cat > /tmp/pws/task.json",
                input=data,
            )
            self.assertEqual(task.stat().st_mode & 0o777, 0o600)
            send("cp", "worker.py", "pws-b25-example:/tmp/pws/worker.py")
            docker.assert_called_with("cp", "worker.py", "pws-b25-example:/tmp/pws/worker.py")

    def test_never_rerun_after_dispatch(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "episode").mkdir()
            (d / "generation-status.json").write_text(
                json.dumps(
                    dict(
                        instance_id=d.name,
                        condition="Q-S",
                        framework="OpenHands-Single",
                        status="technical_unknown",
                        logical_tokens=0,
                    )
                )
            )
            (d / "worker.log").write_text(
                "PermissionError: [Errno 13] Permission denied: '/tmp/pws/task.json'"
            )
            (d / "status.json").write_text(json.dumps("technical_unknown: Worker exit 1"))
            self.assertTrue(before_input(d))
            (d / "episode/api").mkdir()
            self.assertFalse(before_input(d))
