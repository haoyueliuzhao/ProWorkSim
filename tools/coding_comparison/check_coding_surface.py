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

DEST = local.ROOT / "artifacts" / coding.VERSION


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


class AddFourth(Four):
    """Exercise the real mid-task decision menu, validator, registry and scheduler."""

    def control_dynamic(self, w, rt, result, strategy, root):
        from check_adaptation_pilot_entry import Signals

        self.acted = set()
        pk = dict(
            task=prior.b.TASKS[0],
            issue="fixture",
            base_commit="fixture",
            code=[],
            relations=[],
            obligations=[
                dict(id=k, exact_public_quote=k) for k in w.dynamic()["work"]["work_root"]["scope"]
            ],
            confirmed_prerequisites=[],
            candidate_member={"eligible": True},
            team_tokens=5000000,
        )
        plan = team.construct(
            pk,
            prior.b.r.base.graph(pk),
            dict(
                duty="independent_diagnosis",
                scope="both",
                first=team.A,
                additional=[dict(role="entrypoint_reviewer", package="lead")],
            ),
        )
        b = prior.b
        trail = b.r.pilot.VersionTrail(root)
        trail.ada_candidates = []
        observer = b.old.bind(b.r.observer, scope=b.scope)
        obs = observer(trail, pk, dict(status="fixture", graph=plan, tokens=0), b.r.policy.DYNAMIC)(
            None, "coverage", "O2"
        )
        obs.attach(
            w,
            rt,
            dict(instance_id=pk["task"], requirements=pk["obligations"]),
            root,
            Signals(),
            dict(instance_id=pk["task"], problem_statement=pk["issue"], base_commit="fixture"),
        )
        assert set(rt.policies) == set(team.POOL[:3]) and strategy.world is w
        strategy.public = pk["obligations"]
        facts = dict(
            coverage=obs.envelope("organization_fit"),
            event_id="new-work",
            trigger=dict(
                id="new-work", type="organization_fit", possible_gaps=["uncovered obligation"]
            ),
        )
        state = team.planning.native.public_state(w, rt, facts, "O-DYNAMIC")
        state["exit_risks"] = {m: team.planning.exit_risks(w, m) for m in state["execution_access"]}
        state = team.project_state(team.planning.extend_state(w, rt, state, "O-DYNAMIC"))
        assert state["member_pool"] == list(team.POOL)

        def ask(wire, phase):
            assert wire["messages"][0]["content"] == team.policy.MID_PROMPT
            body = json.loads(wire["messages"][-1]["content"])
            choice = next(
                k
                for k, c in body["choices"].items()
                if any(o["operation"] == "JOIN" and o["member"] == team.D for o in c["operations"])
            )
            fields = wire["tools"][0]["function"]["parameters"]["properties"]
            assert choice in fields["choice"]["enum"]
            reply = dict(
                choice=choice, gap="uncovered obligation", review=fields["review"]["enum"][0]
            )
            return dict(
                choices=[
                    dict(
                        finish_reason="tool_calls",
                        message=dict(
                            tool_calls=[
                                dict(
                                    function=dict(name="organization", arguments=json.dumps(reply))
                                )
                            ]
                        ),
                    )
                ]
            )

        decision, trace = strategy.assess(state, ask)
        rec = strategy.apply(w, rt, state, decision)
        assert rec["status"] == "CHANGE" and set(rt.policies) == set(team.POOL)
        for _ in range(18):
            rt.select_next()
            outcome = rt.step()
            assert (outcome.get("response") or {}).get("ok"), str(outcome)[:440]
            if w.protocol()["terminal"]:
                break
        assert (
            self.received
            and self.acted == set(team.POOL)
            and w.protocol()["terminal"] == "DELIVERED"
        )
        local.dump(
            DEST / "mid-join.json",
            dict(
                choice=decision["choice"],
                operations=rec["completed"],
                members=sorted(self.acted),
                close=w.validate_closing_roster()["member_count"],
                terminal=w.protocol()["terminal"],
                scripted=True,
            ),
        )


if __name__ == "__main__":
    DEST.mkdir(exist_ok=True)
    tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v330r2"
    local.configure("Q")
    dump = local.dump
    for key, scenario in (("pair", Pair()), ("four", Four()), ("dynamic", AddFourth())):
        if len(sys.argv) > 1 and key not in sys.argv[1:]:
            continue

        def record(path, data):
            dump(DEST / (key + "-" + path.name), data)

        with patch.object(local, "dump", record):
            sdk.test("Q", submit=True, scenario=scenario)
        print("OK", key)
