"""Drive actual scheduled SDK requests, including publication without work completion."""

import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as policy
from check_local_v321 import Scenario as Base


class Scenario(Base):
    def action(self, member, wire):
        self.count += 1
        tools = {t["function"]["name"]: t["function"] for t in wire["tools"]}
        ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
        assert "workspace" in ctx
        if self.count <= 4:
            return "list_files", {}
        if member == "member_002":
            if self.count == 5:
                return "replace_file", dict(path="sample.py", old="value = 1", new="value = 3")
            if self.count == 7:
                assert "unbound" in tools["fix_patch"]["description"]
                return "fix_patch", dict(task_ids=[], message="Current version")
            if self.count == 9:
                return "handoff_patch", dict(
                    patch_id="patch-1", to_member="member_001", message="For review"
                )
            return "list_files", {}
        if self.count == 8:
            assert ctx["workspace"]["available"][0]["id"] == "patch-1"
            return "integrate_patch", dict(patch_id="patch-1")
        if self.count == 10:
            assert "patch-1" in ctx["workspace"]["included"]
            return "submit_integration", {}
        return "list_files", {}

    def control(self, w, rt, result):
        w.freeze_worker_graph()
        import run_team_v315 as base

        pk = dict(
            obligations=[dict(id=k) for k in w.dynamic()["work"]["work_root"]["scope"]],
            confirmed_prerequisites=[],
            candidate_member={"eligible": True},
            team_tokens=5000000,
        )
        base.r.pilot.opening.activate(w, rt, pk, base.r.base.graph(pk))
        for step in range(1, 11):
            rt.select_next()
            out = rt.step()
            resp = out.get("response") or {}
            assert resp.get("ok"), (step, str(out)[:680])
            if step == 7:
                assert (
                    resp["result"]["binding"] == "unbound"
                    and not w._patch("patch-1")["task_snapshots"]
                )
                assert w._bundle("member_001")[2]["files"]["sample.py"] == "value = 1\n"
        assert w.protocol()["terminal"] == "DELIVERED"
        assert w._bundle("member_001")[2]["files"]["sample.py"] == "value = 3\n"


if __name__ == "__main__":
    key = sys.argv[1]
    policy.install(local, 0)
    local.VERSION = "local-v322"
    local.configure(key)
    from proworksim import software_team_v322 as team
    import check_local_v318

    scenario = Scenario(key)
    scenario.team = team
    check_local_v318.test(key, submit=True, scenario=scenario)
