"""Check only the five-GPU handoff and queue bounds. No GPU or container is started."""

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import native_v358 as runner  # noqa: E402


class Capacity(unittest.TestCase):
    def test_no_duplicate_jobs(self):
        plan = runner.read(runner.AMENDED / "a.json")
        with patch.object(runner, "inherited_jobs", return_value=plan["inherited"]):
            left = runner.handoff(plan)["jobs"]
        self.assertEqual(len(left), 7)
        self.assertEqual(set(map(tuple, plan["jobs"])), set(map(tuple, left + plan["inherited"])))
        with patch.object(runner, "inherited_jobs", return_value=plan["inherited"] + left[:1]):
            with self.assertRaises(RuntimeError):
                runner.handoff(plan)

    def test_parent_counts_toward_five(self):
        with (
            patch.object(runner.pilot, "PROFILE", "v358a5"),
            patch.object(runner, "active_parent_cards", return_value={1}),
            patch.object(runner, "admission", return_value=list(range(8))),
        ):
            self.assertEqual(runner.admit({}), [0, 2, 3, 4])
            self.assertEqual(runner.admit(dict.fromkeys(range(4))), [])

    def test_five_slots_and_sixth_refused(self):
        p = runner.pilot
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            services = {}
            jobs = []

            def start(unit, args, *limits):
                slot = int(args[-1])
                self.assertNotIn(slot, services)
                services[slot] = unit
                folder = root / f"runtime-Q-{slot}"
                folder.mkdir()
                (folder / "service.log").write_text(
                    "GPU KV cache size: 393,216 tokens\nApplication startup complete"
                )
                return unit

            def execute(job, slot, phase):
                jobs.append((tuple(job), slot, phase))
                return 0

            plan = dict(jobs=[[str(i), "D"] for i in range(15)])
            with (
                patch.object(p, "WORK", root),
                patch.object(p.host, "unit_start", side_effect=start),
                patch.object(p.host, "invocation", side_effect=lambda s: s),
                patch.object(p.subprocess, "run"),
                patch.object(p, "execute", side_effect=execute),
                patch.object(p.time, "sleep"),
            ):
                p.queue(
                    plan,
                    admission=lambda _: list(range(8)),
                    capacity_check=lambda _: True,
                    max_cards=5,
                )
                with self.assertRaises(ValueError):
                    p.queue(plan, max_cards=6)
            self.assertEqual(sorted(services), list(range(5)))
            for phase in ("generate", "score"):
                self.assertCountEqual(
                    [j for j, _, typ in jobs if typ == phase], list(map(tuple, plan["jobs"]))
                )
            self.assertEqual(sum(i == 4 and typ == "generate" for _, i, typ in jobs), 3)
