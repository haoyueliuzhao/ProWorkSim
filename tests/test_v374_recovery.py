"""Run in disposable real Git repositories, including the original failure mode."""

import base64
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from proworksim_coding import worker


class TestScratch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        swap = patch.object(worker, "REPO", self.root)
        swap.start()
        self.addCleanup(swap.stop)
        self.git("init", "-q")
        for file in ("edit", "delete"):
            (self.root / file).write_text("old\n")
        self.git("add", ".")
        self.commit()
        self.base = worker.snapshot()

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root).strip()

    def commit(self):
        self.git(
            "-c",
            "user.name=fixture",
            "-c",
            "user.email=a@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-qm",
            "fixture",
        )

    def test_unborn_and_committed_nested_repos_do_not_enter_published_patch(self):
        self.git("init", "-q", "f5_check")
        path = "tmp/a[1]*\n name"
        self.git("init", "-q", path)
        (self.root / path / "local").write_text("comparison only")
        self.git("-C", path, "add", "local")
        self.git(
            "-C",
            path,
            "-c",
            "user.name=test",
            "-c",
            "user.email=a@example.invalid",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "-qm",
            "local",
        )
        self.assertEqual(worker.snapshot(), self.base)
        (self.root / "edit").write_text("new\n")
        (self.root / "delete").unlink()
        (self.root / "tmp/a1keep").write_bytes(b"\x00test")
        (self.root / "staged").write_text("staged\n")
        self.git("add", "staged")
        index = (self.root / ".git/index").read_bytes()
        result = worker.publication(self.base)
        self.assertEqual(set(result["manifest"]), {"edit", "delete", "tmp/a1keep", "staged"})
        self.assertEqual(index, (self.root / ".git/index").read_bytes())
        self.assertTrue((self.root / "f5_check/.git/HEAD").exists())
        self.assertEqual(
            worker.import_candidate(
                self.base, result["tree"], result["digest"], base64.b64decode(result["patch"])
            ),
            result["tree"],
        )

    def test_tracked_gitlink_stays_tracked(self):
        self.git(
            "update-index",
            "--add",
            "--cacheinfo",
            "160000",
            self.git("rev-parse", "HEAD").decode(),
            "lib",
        )
        (self.root / "lib").mkdir()
        tree = worker.snapshot()
        self.assertTrue(self.git("ls-tree", tree, "lib").startswith(b"160000"))

    def test_unrelated_failure_is_not_hidden(self):
        with patch.object(worker, "git", side_effect=subprocess.CalledProcessError(128, "git")):
            with self.assertRaises(subprocess.CalledProcessError):
                worker.snapshot()
