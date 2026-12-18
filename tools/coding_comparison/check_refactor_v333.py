"""No-inference acceptance checks against v332 recorded traces, using the actual SDK."""

from collections import Counter
from pathlib import Path
import json
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import audit_inheritance_v332 as trace
import audit_dependency_v332 as original
import check_coding_surface as sdk

DEST = sdk.DEST
BASE = DEST.with_name("coding-surface-r3") / "audit"


def metrics(report):
    calls = Counter()
    for step in report["steps"]:
        calls.update(step["step"])
    return dict(
        world_classes=report["world_classes"],
        world_reached=len(report["world_reached"]),
        **{
            key: sum(v for k, v in calls.items() if k.endswith("." + key))
            for key in (
                "_tool_project_action",
                "_tool_definitions",
                "_action_delivery_checklist",
                "_action_delivery_readiness",
                "_review_needed",
                "_action_dynamic_status",
                "_action_submit_integration",
                "load",
                "save",
                "put",
                "_bundle",
                "test_receipt",
            )
        },
    )


class Pair(sdk.Pair):
    def control(self, w, rt, result):
        assert w.org_current_identity.__func__ is sdk.team.World.org_current_identity
        self.report = trace.observe(w, rt, lambda: sdk.Pair.control(self, w, rt, result))


class Dependency(original.Dependency):
    def action(self, member, wire):
        if self.completed and member == original.A:
            tools = {t["function"]["name"]: t["function"] for t in wire["tools"]}
            self.post_tools = dict(
                edit="replace_file" in tools,
                integrate="integrate_patch" in tools,
                submit="submit_integration" in tools,
            )
            assert self.post_tools["edit"], self.post_tools
            if not getattr(self, "continued", False):
                self.continued = True
                return "replace_file", dict(
                    path="sample.py", old="value = 2", new="value = 2  # accepted"
                )
            if not getattr(self, "second_edit", False):
                self.second_edit = True
                return "create_file", dict(path="downstream.py", text="from sample import value\n")
            if not getattr(self, "checked_status", False):
                self.checked_status = True
                return "dynamic_status", dict(view="package", task_id=original.DOWN)
            if not getattr(self, "published_result", False):
                self.published_result = True
                return "fix_patch", dict(task_ids=[original.DOWN], message="downstream result")
            return "submit_integration", {}
        return super().action(member, wire)

    def control(self, w, rt, result):
        super().control(w, rt, result)
        steps = self.report["steps"]
        done = next(row for row in steps if row["tool"] == "complete_work")
        assert done["published"] == done["included"] == ["patch-1"] and not done["missing"]
        assert sum(row["tool"] == "integrate_patch" for row in steps) == 1
        assert w.dynamic()["work"][original.UP]["completion"]["patch_id"] == "patch-1"
        assert not w._patch("patch-1")["task_snapshots"]
        assert original.DOWN in w._patch("patch-2")["task_snapshots"]
        assert w.dynamic()["adopted_at_start"][original.DOWN]["patches"] == {original.UP: "patch-1"}
        assert "downstream.py" in w._bundle(original.A)[2]["files"]
        self.report.pop("same_published_source")
        self.report.update(reused_publication="patch-1", downstream_publication="patch-2")


def main():
    DEST.mkdir(exist_ok=True)
    local = sdk.local
    sdk.tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v330r2"
    local.configure("Q")
    for name, case in (("dependency", Dependency()), ("pair", Pair())):
        if len(sys.argv) > 1 and name not in sys.argv[1:]:
            continue
        with patch.object(local, "dump", lambda *a: None):
            sdk.sdk.test("Q", submit=True, scenario=case)
        if name == "pair":
            old = json.loads((BASE / "v332.json").read_bytes())

            def steps(trace):
                return [(s["actor"], s["tool"]) for s in trace["steps"]]

            assert steps(old) == steps(case.report)
            comparison = dict(v332=metrics(old), v333=metrics(case.report))
            print(comparison)
            for key in (
                "_action_delivery_checklist",
                "_review_needed",
                "_action_delivery_readiness",
                "_action_submit_integration",
            ):
                assert not comparison["v333"][key], key
            assert comparison["v333"]["put"] == 2
            case.report["comparison"] = comparison
        (DEST / (name + "-audit.json")).write_text(json.dumps(case.report, indent=2) + "\n")
        print("OK", name, flush=True)


if __name__ == "__main__":
    main()
