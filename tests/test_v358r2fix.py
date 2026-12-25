"""Regression checks for live assignments and disjoint v358r2 repair outcomes."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/coding_comparison"))
import recover_v358r2 as fix  # noqa: E402
from proworksim_coding.linked_views import build  # noqa: E402
from proworksim_coding.delegation import opening  # noqa: E402
from test_native_v3562 import timeline  # noqa: E402


class DeliveryState(TestCase):
    def test_review_preserves_dependency_until_export(self):
        for state in ("FINISH_REVIEW", "DELIVERY_BLOCKED"):
            with self.subTest(state=state):
                t = timeline()
                t.task.update(sfd="D", four_views=True, structured=True)
                opening(t)
                t.emit("delivery_state", "A", status="FINISH_REQUESTED", explicit=False)
                t.emit("delivery_state", "A", status=state)
                t.emit(
                    "assigned", "B", "P3", definition=dict(wait_for="next_candidate", deadline=7)
                )
                g = build(t.task, t.events, t.registry)
                self.assertEqual(g["organization"]["active"], dict(A="AS:P1", B="AS:P3"))
                edges = [
                    (e["source"], e["target"])
                    for e in g["organization"]["edges"]
                    if e["type"] == "DEPENDS_ON"
                ]
                self.assertEqual(edges, [("AS:P3", "AS:P1")])
                t.emit("delivery_state", "A", status="EXPORTING")
                t.emit("delivery_state", "A", status="DELIVERY_BLOCKED", digest="not-submitted")
                self.assertFalse(build(t.task, t.events, t.registry)["organization"]["active"])

    def test_result_partitions(self):
        plan = fix.r.read(fix.MANIFEST)
        a, b = (fix.r.read(fix.ART / (k + ".json")) for k in "ab")
        self.assertEqual(plan["jobs"][2:], b["jobs"])
        self.assertEqual(len(plan["jobs"]), len(set(map(tuple, plan["jobs"]))))
        with TemporaryDirectory() as tmp:
            old = Path(tmp) / "old"
            new = Path(tmp) / "new"
            for root, jobs in [(old, plan["retained"]), (new, plan["jobs"])]:
                for iid, arm in jobs:
                    for folder in ("scores", "generation"):
                        (root / folder / arm / iid).mkdir(parents=True)

            def report(directory, panel, *, publish):
                return dict(rows=[dict(task=i, arm=a) for i, a in panel["jobs"]])

            with (
                patch.object(fix, "ORIGINAL", old),
                patch.object(fix.r, "report", report),
                patch.object(fix.P, "log") as log,
            ):
                fix.publish(new, a, b, plan)
            self.assertEqual([x.args[0] for x in log.call_args_list], ["panel_report"] * 3)
            iid, arm = fix.DIAGNOSTIC
            self.assertEqual(
                (new / "a" / "generation" / arm / iid).resolve(), old / "generation" / arm / iid
            )
            self.assertEqual(
                (new / "diagnostic" / "generation" / arm / iid).resolve(),
                new / "generation" / arm / iid,
            )
            rows = fix.r.read(new / "a" / "metrics.json")["rows"]
            self.assertEqual(
                [(x["task"], x["arm"]) for x in rows if x["origin"] == fix.PROFILE], [fix.RESTORE]
            )
            self.assertEqual(len(fix.r.read(new / "b" / "metrics.json")["rows"]), 12)
