"""Pure allocation tests, plus a staggered v358b launch with synthetic services."""

from collections import Counter
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.append(str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import native_v339 as pilot  # noqa: E402


def units(*limits):
    return {
        slot: dict(capacity=cap, ready_at=100 if cap else None, start=0)
        for slot, cap in enumerate(limits)
    }


class BalancedDispatch(TestCase):
    def test_ten_and_twelve(self):
        pool = units(3, 3, 3, 3, 3)
        self.assertEqual(pilot.balanced_slots(pool, {}, 10, 100), list(range(5)) * 2)
        self.assertEqual(pilot.balanced_slots(pool, {}, 12, 100), list(range(5)) * 2 + [0, 1])

    def test_staggered_loading_and_timeout(self):
        pool = units(3, 3, 3, 3, 0)
        early = pilot.balanced_slots(pool, {}, 10, 100)
        self.assertEqual(early, list(range(4)) * 2)
        self.assertEqual(pilot.balanced_slots(pool, Counter(early), 2, 189), [])
        self.assertEqual(pilot.balanced_slots(pool, Counter(early), 2, 190), [0, 1])
        pool[4].update(capacity=3, ready_at=167)
        self.assertEqual(pilot.balanced_slots(pool, Counter(early), 2, 167), [4, 4])

    def test_mixed_capacity_and_rolling_refill(self):
        pool = units(1, 3, 2, 3, 3)
        self.assertEqual(pilot.balanced_slots(pool, {0: 1, 1: 2, 2: 1, 3: 2}, 4, 110), [4, 2, 4, 1])
        self.assertEqual(
            pilot.balanced_slots(pool, {}, 19, 120), [0, 1, 2, 3, 4, 1, 2, 3, 4, 1, 3, 4]
        )
        self.assertEqual(pilot.balanced_slots(units(0, 0), {}, 4, 300), [])
        self.assertEqual(pilot.balanced_slots(units(0, 3), {}, 1, 100), [1])
        self.assertEqual(pilot.balanced_slots(units(3, 3), {0: 2, 1: 2}, 3, 120), [0, 1])

    def test_queue_reserves_last_replica_share(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            clock = [0]
            assigned = []
            released = []
            log = "GPU KV cache size: 393,216 tokens\nApplication startup complete"

            def start(name, args, *limits):
                i = int(args[-1])
                path = root / f"runtime-Q-{i}"
                path.mkdir()
                if i != 4:
                    (path / "service.log").write_text(log)
                return name

            def advance(seconds):
                clock[0] += seconds
                if clock[0] == 4:
                    (root / "runtime-Q-4/service.log").write_text(log)

            class Pool:
                def __init__(self, *args):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    pass

                def submit(self, fn, job, slot, phase):
                    assigned.append((job, slot, phase))
                    return self.Job()

                class Job:
                    def done(self):
                        return clock[0] >= 8

                    def result(self):
                        return 0

            def stop(args, **kw):
                released.append(args[-1])

            plan = dict(jobs=[[str(i), "S"] for i in range(12)])
            with (
                patch.object(pilot, "WORK", root),
                patch.object(pilot.host, "unit_start", side_effect=start),
                patch.object(pilot.host, "invocation", side_effect=lambda unit: unit),
                patch.object(pilot.subprocess, "run", side_effect=stop),
                patch.object(pilot.time, "monotonic", side_effect=lambda: clock[0]),
                patch.object(pilot.time, "sleep", side_effect=advance),
                patch.object(pilot, "ThreadPoolExecutor", Pool),
            ):
                pilot.queue(
                    plan,
                    admission=lambda _: list(range(5)),
                    capacity_check=lambda _: True,
                    max_cards=5,
                )
            for stage in ("generate", "score"):
                items = [(j, s) for j, s, p in assigned if p == stage]
                self.assertEqual([j for j, s in items], plan["jobs"])
                self.assertEqual(Counter(s for j, s in items), {0: 3, 1: 3, 2: 2, 3: 2, 4: 2})
            self.assertEqual(len(set(released)), 5)
