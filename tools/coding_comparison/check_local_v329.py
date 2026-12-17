"""No-model controls: native membership, evidence receipt, OSA input and delivery."""

from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_inference_v318 as local
import local_tools_v320 as tools
import check_local_v318 as sdk
import run_team_v315 as b
from proworksim import software_team_v329 as v

ROOT = local.ROOT
OUT = ROOT / "artifacts/local-v330"


class Trial:
    members = v.POOL
    dynamic = True
    team = v
    started = False
    message = False

    def control(self, w, rt, result):
        self.acted = set()
        w.freeze_worker_graph()
        pk = dict(
            obligations=[dict(id=k) for k in w.dynamic()["work"]["work_root"]["scope"]],
            confirmed_prerequisites=[],
            candidate_member={"eligible": True},
            team_tokens=5000000,
        )
        plan = v.construct(
            pk,
            b.r.base.graph(pk),
            dict(
                duty="independent_diagnosis",
                scope="both",
                first=v.A,
                additional=[
                    dict(role="entrypoint_reviewer", package="lead"),
                    dict(role="regression_auditor", package="lead"),
                ],
            ),
        )
        rec = v.opening.activate(w, rt, pk, plan)
        assert set(rt.policies) == set(v.POOL)
        emit = rt.emit

        def audit(actor, kind, data):
            if kind == "interface_error":
                print(actor, data, flush=True)
            return emit(actor, kind, data)

        rt.emit = audit
        for _ in range(18):
            rt.select_next()
            o = rt.step()
            assert (o.get("response") or {}).get("ok"), str(o)[:430]
            if w.protocol()["terminal"]:
                break
        assert w.protocol()["terminal"] == "DELIVERED", result
        assert all(m in {x["member"] for x in result} for m in v.POOL)
        assert self.received
        findings = w.audit_state()["organization_findings"]
        assert any(f["producer"] == v.D and f["hypothesis"] == "public alternate" for f in findings)
        local.dump(
            OUT / "roster.json",
            dict(
                members=list(rt.policies),
                steps=[x["tool"] for x in result],
                facts=findings,
                close=w.validate_closing_roster()["member_count"],
                ops=rec["operations"],
            ),
        )

    def action(self, member, wire):
        self.acted.add(member)
        body = json.loads(wire["messages"][-1]["content"])
        org = body["organization_context"]
        assert member == org["member"] and set(org["members"]) == set(v.POOL)
        if member in (v.D, v.C):
            assert any(x["member_assignment"]["duties"] for x in org["assignments"])
        if member == v.D and not self.message:
            self.message = True
            return "send_message", dict(
                task_id="implementation",
                recipient=v.A,
                body="Finding: public alternate\nEvidence: public sample.py\nUncertainty: unchecked",
            )
        if member == v.A:
            if not self.started:
                self.started = True
                return "replace_file", dict(path="sample.py", old="value = 1", new="value = 3")
            if "public alternate" in str(wire["messages"]):
                self.received = True
                if self.acted == set(self.members):
                    return "submit_integration", {}
        return "list_files", {}


class Solo:
    members = (v.A,)
    team = v
    arm = "S"
    dynamic = False
    organization_id = "S1"
    count = 0

    def control(self, w, rt, result):
        for i in range(2):
            rt.select_next()
            out = rt.step()
            assert out.get("response", {}).get("ok"), str(out)[:330]
        assert w.protocol()["terminal"] == "DELIVERED"

    def action(self, member, wire):
        assert member == v.A
        self.count += 1
        if self.count == 1:
            return "replace_file", dict(path="sample.py", old="value = 1", new="value = 3")
        return "submit_integration", {}


if __name__ == "__main__":
    tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v330"
    local.configure("Q")
    sdk.test("Q", submit=True, scenario=Trial())
    sdk.old_dump = local.dump
    local.dump = lambda path, data: sdk.old_dump(
        OUT / "solo.json" if path.name == "sdk-Q.json" else path, data
    )
    sdk.test("Q", submit=True, scenario=Solo())
