"""Real SDK and scripted local responses. No generation or official scoring."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_local_v318 as harness
import local_inference_v318 as local
import local_tools_v320 as policy

A, B = "member_001", "member_002"


class Scenario:
    dynamic = False

    def __init__(self, team, diverge):
        self.team = SimpleNamespace(
            Strategy=team.Strategy,
            workflow=lambda strategy, spec, unused, limit: team.workflow(
                strategy, spec, "D", limit
            ),
        )
        self.diverge = diverge
        self.turns = {A: 0, B: 0}
        self.merged = False
        self.changed = False
        self.rejected = False
        self.markers = None

    def action(self, member, wire):
        self.turns[member] += 1
        ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
        private = ctx["independent_work"]
        ws = ctx["workspace"]
        if self.turns[member] == 1:
            return "read_file", {"path": "sample.py"}
        if self.turns[member] == 2:
            assert private["history"]["first_read"]["prior_to_exchange"]
            return "work_note", dict(key="hypothesis", text="Independent fixture for " + member)
        assert private["history"]["first_note"]["prior_to_exchange"]
        assert "Independent fixture for " + (B if member == A else A) not in str(wire["messages"])
        if member == B:
            if self.turns[B] == 3:
                return "replace_file", dict(path="sample.py", old="value = 1", new="value = 2")
            if self.turns[B] == 4:
                return "fix_patch", dict(task_ids=[], message="First")
            if self.merged and (not self.diverge or self.changed):
                if ws["version"]["version_id"] == "v2":
                    return "replace_file", dict(path="sample.py", old="value = 2", new="value = 3")
                if not ctx["current_publications"]:
                    return "fix_patch", dict(task_ids=[], message="Revision")
        elif not self.merged and ws["available"]:
            assert private["signal"]["patch"] == "patch-1"
            return "integrate_patch", dict(patch_id="patch-1")
        elif self.merged:
            if self.diverge and not self.changed:
                return "replace_file", dict(path="sample.py", old="value = 2", new="value = 4")
            if "patch-2" in ws["included"]:
                if self.markers:
                    assert ctx["conflicts"] == ["sample.py"] and "Resolve" in ctx["next_choice"]
                    if self.rejected:
                        return "replace_file", dict(
                            path="sample.py", old=self.markers, new="value = 5\n"
                        )
                return "submit_integration", {}
            if ws["available"]:
                assert ctx["overlapping_changes"]["patches"] == [
                    dict(patch="patch-2", paths=["sample.py"])
                ]
                return "integrate_patch", dict(patch_id="patch-2")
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
        for _ in range(26):
            rt.select_next()
            out = rt.step()
            response = out.get("response") or {}
            tool = result[-1]["tool"]
            if not response.get("ok"):
                assert tool == "submit_integration" and self.markers and not self.rejected, str(
                    out
                )[:540]
                assert (
                    "unresolved_integration_conflict" in str(response)
                    and not w.protocol()["terminal"]
                    and not w._software()["deliveries"]
                )
                self.rejected = True
                continue
            if tool == "integrate_patch":
                if not self.merged:
                    self.merged = True
                else:
                    assert response["result"]["conflict_count"] == int(self.diverge)
                    if self.diverge:
                        self.markers = w._bundle(A)[2]["files"]["sample.py"]
                        assert "<<<<<<< working-copy" in self.markers
            if tool == "replace_file" and out["worker_id"] == A:
                self.changed = True
                self.markers = None
            if w.protocol()["terminal"]:
                break
        assert self.rejected == self.diverge and w.protocol()["terminal"] == "DELIVERED"
        assert len(w._software()["deliveries"]) == 1
        assert w._bundle(A)[2]["files"]["sample.py"] == (
            "value = 5\n" if self.diverge else "value = 3\n"
        )
        assert w._bundle(B)[2]["files"]["sample.py"] == "value = 3\n"


if __name__ == "__main__":
    policy.install(local, 0)
    local.configure("Q")
    from proworksim import software_team_v325 as team

    for case in ("update", "divergence"):
        local.VERSION = "local-v326.1/" + case
        (local.ROOT / "artifacts" / local.VERSION).mkdir(parents=True, exist_ok=True)
        harness.test("Q", submit=True, scenario=Scenario(team, case == "divergence"))
