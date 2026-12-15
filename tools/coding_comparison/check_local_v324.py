"""Exercise handoff recovery through scheduled SDK tools. No model calls or server changes."""

from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as policy
from check_local_v321 import Scenario as Base


class Scenario(Base):
    def action(self, member, wire):
        self.count += 1
        n = self.count
        ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
        tools = {t["function"]["name"]: t["function"] for t in wire["tools"]}
        if n <= 4:
            return "list_files", {}
        if n == 5:
            assert member == "member_002"
            return "replace_file", dict(path="sample.py", old="value = 1", new="value = 3")
        if n in (6, 7):
            assert member == "member_002", (n, member)
            assert (
                "fix_patch" in ctx["next_choice"]
                and "Never type auto" in tools["complete_work"]["description"]
            )
            if n == 7:
                assert ctx["handoff_rejection"] == "unknown_published_patch"
            if n == 6 or not self.dynamic:
                return "complete_work", dict(task_id="public_check", patch_id="auto")
            return "fix_patch", dict(task_ids=[], message="Current version")
        if not self.dynamic and n == 8:
            assert member == "member_001"
            assert ctx["handoff_status"]["members"][0]["state"] == "unpublished"
            assert not ctx["workspace"]["available"] and "EMPTY" in ctx["next_choice"]
            assert "value = 3" not in str(wire["messages"])
            self.signer = ctx["handoff_status"]
            return "list_files", {}
        if not self.dynamic and n == 9:
            return "fix_patch", dict(task_ids=[], message="Release after retry")
        if n == (8 if self.dynamic else 10):
            assert member == "member_001"
            assert ctx["workspace"]["available"][0]["id"] == "patch-1"
            assert ctx["handoff_status"]["members"][0]["state"] == "published"
            return "integrate_patch", dict(patch_id="patch-1")
        if n == (9 if self.dynamic else 11):
            return "handoff_patch", dict(
                patch_id="patch-1", to_member="member_001", message="Available"
            )
        assert member == "member_001" and "patch-1" in ctx["workspace"]["included"]
        return "submit_integration", {}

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
        for n in range(1, 11 if self.dynamic else 13):
            rt.select_next()
            out = rt.step()
            resp = out.get("response") or {}
            if n == 6:
                assert (
                    not resp["ok"]
                    and "unknown_published_patch" in str(resp)
                    and "org_status" not in str(resp)
                ), str(out)[:800]
                status = self.team.public_progress(rt)
                assert status["members"][0]["last_rejection"] == "unknown_published_patch"
                assert status["protected_next"] == "member_002"
                assert "sample.py" not in str(status)
                self.draft = status
            elif n == 7 and not self.dynamic:
                assert not resp["ok"] and rt.protected() is None
            else:
                assert resp.get("ok"), (n, str(out)[:740])
            if n in (5, 6, 7):
                assert w._bundle("member_001")[2]["files"]["sample.py"] == "value = 1\n"
            if n == (7 if self.dynamic else 9):
                assert resp["result"]["binding"] == "unbound"
        assert w.protocol()["terminal"] == "DELIVERED"
        assert w._bundle("member_001")[2]["files"]["sample.py"] == "value = 3\n"


if __name__ == "__main__":
    key = sys.argv[1]
    policy.install(local, 0)
    local.VERSION = "local-v324"
    local.configure(key)
    from proworksim import software_team_v324 as team
    import check_local_v318

    scenario = Scenario(key)
    scenario.team = team
    folder = local.ROOT / "artifacts/local-v324"
    folder.mkdir(exist_ok=True)
    check_local_v318.test(key, submit=True, scenario=scenario)
    local.dump(
        folder / f"handoff-{key}.json",
        dict(protected=scenario.draft, signer_after_retry=getattr(scenario, "signer", None)),
    )
