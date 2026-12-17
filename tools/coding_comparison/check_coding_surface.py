"""Exercise the streamlined contract in a real managed SDK session without model inference."""

import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jsonschema import Draft202012Validator
import check_local_v318 as sdk
import check_local_v329 as prior
import local_inference_v318 as local
import local_tools_v320 as tools
from proworksim import software_team_v329 as team
from proworksim import software_coding_surface as coding

DEST = local.ROOT / "artifacts/coding-surface-r1"


def choose(wire, dynamic, name, args):
    catalog = {x["function"]["name"]: x["function"]["parameters"] for x in wire["tools"]}
    assert not set(catalog) & (
        coding.RETIRED
        | {
            "begin_work",
            "complete_work",
            "complete_evidence",
            "reopen_work",
            "adopt_evidence",
            "review_evidence",
        }
    )
    assert wire["messages"][0]["content"].startswith(coding.PROMPT)
    msg = catalog["send_message"]["properties"]
    assert ("organization_request" in msg) == dynamic
    assert (coding.OSA in msg["recipient"]["enum"]) == dynamic
    assert name in catalog, (name, list(catalog))
    Draft202012Validator(catalog[name]).validate(args)
    return name, args


class Pair:
    dynamic = False
    members = (team.A, team.B)
    arm = "B"
    team = team
    sent = False
    edited = False
    published = False
    merged = False

    def control(self, w, rt, result):
        w.freeze_worker_graph()
        actual = {t["name"] for t in rt.policies[team.A].definitions}
        assert actual == coding.WORKER_TOOLS, actual ^ coding.WORKER_TOOLS
        pk = dict(
            obligations=[dict(id=k) for k in w.dynamic()["work"]["work_root"]["scope"]],
            confirmed_prerequisites=[],
            candidate_member={"eligible": True},
            team_tokens=5000000,
        )
        plan = team.construct(
            pk,
            prior.b.r.base.graph(pk),
            dict(duty="partner_implements", scope="both", first=team.B, additional=[]),
        )
        team.opening.activate(w, rt, pk, json.loads(json.dumps(plan)))
        for _ in range(14):
            rt.select_next()
            o = rt.step()
            r = o.get("response") or {}
            assert r.get("ok"), str(o)[:620]
            if w.protocol()["terminal"]:
                break
        assert w.protocol()["terminal"] == "DELIVERED" and self.merged and self.sent
        submitted = w._software()["deliveries"][0]
        assert submitted["actor_id"] == team.A and self.patch in submitted["included_patch_ids"]
        assert "value = 4" in w._bundle(team.A)[2]["files"]["sample.py"]
        assert len(w._software()["patches"]) == 1
        assert not w._software()["patches"][self.patch]["task_snapshots"]
        assert not any(t["completion"] for t in w.dynamic()["work"].values())
        local.dump(
            DEST / "merged.json",
            dict(
                sdk_registered=sorted(actual),
                closure_actions=0,
                submitted_by=submitted["actor_id"],
                integrated=self.patch,
                source_checked=True,
            ),
        )

    def action(self, member, wire):
        body = json.loads(wire["messages"][-1]["content"])
        ws = body["decision_context"]["workspace"]
        assert member == body["organization_context"]["member"]
        if member == team.B:
            if not self.edited:
                self.edited = True
                return choose(
                    wire,
                    False,
                    "replace_file",
                    dict(path="sample.py", old="value = 1", new="value = 4"),
                )
            if not self.published:
                self.published = True
                return choose(wire, False, "fix_patch", dict(message="Changed sample"))
            if not self.sent:
                self.sent = True
                return choose(
                    wire,
                    False,
                    "send_message",
                    dict(recipient=team.A, body="Finding: changed sample"),
                )
        elif ws["available"] and not self.merged:
            self.patch = ws["available"][0]["id"]
            self.merged = True
            return choose(wire, False, "integrate_patch", dict(patch_id=self.patch))
        elif self.merged and self.sent and "changed sample" in str(wire["messages"]):
            return choose(wire, False, "submit_integration", {})
        return choose(wire, False, "list_files", {})


class Four(prior.Trial):
    def action(self, member, wire):
        name, args = super().action(member, wire)
        if name == "send_message":
            args.pop("task_id")
        return choose(wire, True, name, args)


if __name__ == "__main__":
    DEST.mkdir(exist_ok=True)
    tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v330r2"
    local.configure("Q")
    dump = local.dump
    for key, scenario in (("pair", Pair()), ("four", Four())):

        def record(path, data):
            dump(DEST / (key + "-" + path.name), data)

        with patch.object(local, "dump", record):
            sdk.test("Q", submit=True, scenario=scenario)
        print("OK", key)
