"""Real local SDK, scripted tools, isolated workspace. Never dispatches inference."""

from pathlib import Path
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as policy


class Scenario:
    def __init__(self, key):
        self.dynamic = key == "Q"
        self.count = 0
        self.confirm = None

    def action(self, member, wire):
        self.count += 1
        tools = {t["function"]["name"]: t["function"] for t in wire["tools"]}
        if "write_file" in tools:
            assert "confirm_overwrite" in tools["write_file"]["parameters"]["properties"], (
                "no_token"
            )
        assert "final_steps_after_package_chain" not in str(wire["messages"]), "legacy"
        ctx = json.loads(wire["messages"][-1]["content"])["decision_context"]
        assert "message_routes" in ctx
        if self.count == 5:
            assert ctx["repeat"]["count"] == 2
        if self.count <= 4:
            return "list_files", {}
        if self.count == 5:
            return "send_message", dict(
                task_id="implementation", recipient="member_001", body="Report for the owner."
            )
        if self.count == 7:
            return "send_message", dict(
                task_id="public_check", recipient="member_001", body="General report."
            )
        if member != "member_001":
            return "read_file", dict(path="sample.py")
        if self.count == 6:
            return "write_file", dict(path="sample.py", text="value = (\n")
        if self.count == 8:
            return "write_file", dict(
                path="sample.py", text="value = (\n", confirm_overwrite=self.confirm
            )
        if self.count == 10:
            return "replace_file", dict(path="sample.py", old="value = (", new="value = 2")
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
        for step in range(1, 13):
            rt.select_next()
            out = rt.step()
            response = out.get("response") or {}
            if step == 5:
                if self.dynamic:
                    assert (
                        response["result"]["channel_request"]["status"] == "pending"
                        and not response["result"]["delivered"]
                    ), str(out)[:390]
                else:
                    assert "fixed_route_unavailable" in str(response) and not w.control().get(
                        "channel_requests"
                    ), str(out)[:390]
            elif step == 7:
                assert response["result"]["message_sequence"], str(out)[:390]
            elif step == 6:
                assert not response.get("ok") and "whole_file_risk" in str(response), str(out)[:480]
                self.confirm = response["error"]["rejection"]["context"]["confirm_overwrite"]
                assert w._bundle("member_001")[2]["files"]["sample.py"] != "value = (\n"
            else:
                assert response.get("ok"), str(out)[:420]
                if step in (3, 4):
                    assert response["result"]["repeated_lookup"]["count"] == 2
                if step == 8:
                    assert w._bundle("member_001")[2]["files"]["sample.py"] == "value = (\n"
        assert w.protocol()["terminal"] == "DELIVERED"
        assert w._bundle("member_001")[2]["files"]["sample.py"] == "value = 2\n"


if __name__ == "__main__":
    key = sys.argv[1]
    policy.install(local, 0)
    local.VERSION = "local-v321"
    local.WORK = local.WEIGHTS / "v321"
    local.configure(key)
    from proworksim import software_team_v321 as team
    import check_local_v318

    scenario = Scenario(key)
    scenario.team = team
    check_local_v318.test(key, submit=True, scenario=scenario)
