"""The resource change affects Django's implicit process count, never scoring or other projects."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from proworksim_coding.actor import Actor


class Recovery(TestCase):
    def test_only_django_gets_serial_default(self):
        for runner in ("django", "pytest", None):
            config = dict(
                actor_image="sha256:" + "0" * 64,
                issue="fixture",
                base_tree="base",
                actor_head="sha",
                public_tests={"runner": runner} if runner else None,
            )
            with (
                TemporaryDirectory() as folder,
                patch("proworksim_coding.actor.subprocess.Popen") as popen,
                patch.object(Actor, "read", return_value={"ready": "base"}),
            ):
                obj = Actor(config, "A", True, Path(folder), "fixture")
                args = popen.call_args.args[0]
                self.assertEqual(args.count("DJANGO_TEST_PROCESSES=1"), int(runner == "django"))
                obj.close()

    def test_eof_preserves_exit_code_without_inferring_oom(self):
        obj = Actor.__new__(Actor)
        obj.member = "A"
        obj.pending = b""
        obj.proc = MagicMock()
        obj.proc.poll.return_value = None
        obj.proc.wait.return_value = 137
        with (
            patch("proworksim_coding.actor.select.select", return_value=([1], [], [])),
            patch("proworksim_coding.actor.os.read", return_value=b""),
        ):
            with self.assertRaisesRegex(RuntimeError, "Exit code: 137"):
                obj.read(1)
