"""Recovery tests run on temporary files only. No GPU, docker or launch."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import recover_v358r1 as r  # noqa: E402


class Recovery(TestCase):
    def test_only_interrupted_cells(self):
        manifest = r.READ(r.MANIFEST)
        plan = r.READ(r.ART / "a.json")
        keep = {tuple(x["job"]) for x in manifest["retained"]}
        retry = set(map(tuple, manifest["jobs"]))
        self.assertEqual(retry, r.FAILED)
        self.assertEqual(len(keep), 7)
        self.assertFalse(keep & retry)
        self.assertEqual(keep | retry, set(map(tuple, plan["jobs"])))
        self.assertEqual(r.old.digest(r.HERE), manifest["source"])

    def test_handoff(self):
        for condition in ("ok", "missing", "usage", "pause"):
            with self.subTest(condition=condition), TemporaryDirectory() as tmp:
                a, work = Path(tmp) / "original", Path(tmp) / "recovery"
                manifest = r.READ(r.MANIFEST)
                plan = r.READ(r.ART / "a.json")
                for kind in ("generation", "scores"):
                    (work / kind).mkdir(parents=True)
                    for x in manifest["retained"]:
                        iid, arm = x["job"]
                        (a / kind / arm / iid).mkdir(parents=True)
                rows = [
                    dict(task=i, arm=m, terminal=True, tokens_match=True, code=False)
                    for i, m in plan["jobs"]
                ]
                if condition == "missing":
                    rows[-1]["code"] = None
                if condition == "usage":
                    rows[-1]["tokens_match"] = False
                if condition == "pause":
                    (work / "PAUSE").touch()
                with (
                    patch.object(r, "ORIGINAL", a),
                    patch.object(r.PILOT, "WORK", work),
                    patch.object(r.old, "report", return_value=dict(rows=rows, groups={})),
                    patch.object(r.subprocess, "run") as launch,
                ):
                    r.merge(plan, manifest)
                    self.assertEqual(launch.call_count, int(condition == "ok"))
                    self.assertEqual((a / "phase-complete.json").exists(), condition == "ok")
                    self.assertEqual(sum(x["origin"] == r.PROFILE for x in rows), 3)
                    self.assertEqual(len(list((work / "scores").glob("*/*"))), 7)
