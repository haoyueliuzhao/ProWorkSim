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
    assert set(msg) == {"recipient", "body", "task_id"}
    assert (coding.REQUEST in catalog) == dynamic
    assert coding.OSA not in msg["recipient"]["enum"]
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
    checked = False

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
        for _ in range(20):
            rt.select_next()
            o = rt.step()
            r = o.get("response") or {}
            assert r.get("ok"), str(o)[:620]
            if (o.get("decision") or {}).get("action") == "integrate_patch":
                self.conflicts = r["result"]["conflict_count"]
            if (o.get("decision") or {}).get("action") == "run_tests":
                check = r["result"]
                assert check["executed"] and check.get("versioned_test"), list(check)
                receipt = check["test_receipt"]
                assert (
                    receipt["source_reference"]
                    == w.org_current_identity(team.A)["source_reference"]
                )
                assert receipt["test_sequence"] == check["versioned_test"]["test_sequence"]
                self.test_status = check["versioned_test"]["execution_status"]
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
                merge_conflicts=self.conflicts,
                public_test_on_merged_tree=self.test_status,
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
            if not self.checked:
                self.checked = True
                return choose(wire, False, "run_tests", {})
            return choose(wire, False, "submit_integration", {})
        return choose(wire, False, "list_files", {})


class Conflict(Pair):
    started = False
    repaired = False

    def action(self, member, wire):
        if member == team.A and not self.started:
            self.started = True
            return choose(
                wire,
                False,
                "replace_file",
                dict(path="sample.py", old="value = 1", new="value = 3"),
            )
        if member == team.A and self.merged and not self.repaired:
            assert self.conflicts == 1
            self.repaired = True
            return choose(wire, False, "write_file", dict(path="sample.py", text="value = 4\n"))
        return super().action(member, wire)


class Four(prior.Trial):
    def action(self, member, wire):
        name, args = super().action(member, wire)
        if name == "send_message":
            args.pop("task_id")
        return choose(wire, True, name, args)


class AddFourth(Four):
    """Exercise the real mid-task decision menu, validator, registry and scheduler."""

    selection = dict(
        duty="independent_diagnosis",
        scope="both",
        first=team.A,
        additional=[dict(role="entrypoint_reviewer", package="lead")],
    )

    def prepare(self, w, rt, strategy, root):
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
            self.selection,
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
        assert set(rt.policies) == set(plan["members"]) and strategy.world is w
        strategy.public = pk["obligations"]
        return obs

    def decide(self, w, rt, strategy, obs):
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
            choice = next(k for k, c in body["choices"].items() if self.pick(c["operations"]))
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
        assert rec["status"] == "CHANGE", rec
        return rec, decision

    def pick(self, ops):
        return any(o["operation"] == "JOIN" and o["member"] == team.D for o in ops)

    def control_dynamic(self, w, rt, result, strategy, root):
        obs = self.prepare(w, rt, strategy, root)
        rec, decision = self.decide(w, rt, strategy, obs)
        assert set(rt.policies) == set(team.POOL)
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


class Takeover(AddFourth):
    members = (team.A, team.B)
    selection = dict(duty="partner_implements", scope="both", first=team.B, additional=[])
    package = "partner_implementation"
    resumed = False
    edited = False
    reported = False
    selected = False

    def pick(self, ops):
        return any(o.get("role") == team.flow.RESUME and o["member"] == team.A for o in ops)

    def action(self, member, wire):
        catalog = {t["function"]["name"]: t["function"]["parameters"] for t in wire["tools"]}

        def choose_tool(name, **args):
            assert name in catalog, (name, sorted(catalog))
            Draft202012Validator(catalog[name]).validate(args)
            return name, args

        if member == team.B:
            if not self.edited:
                self.edited = True
                return choose_tool(
                    "replace_file", path="sample.py", old="value = 1", new="value = 2"
                )
            return choose_tool("staff_done", reason="Ending without publishing")
        if not self.reported:
            self.reported = True
            return choose_tool(
                coding.REQUEST,
                blocker="missing implementation",
                task_id=self.package,
                file_scope=dict(worker="member_999", paths=["sample.py"]),
            )
        if not self.resumed:
            return choose_tool("list_files")
        if "begin_work" in catalog and not self.selected:
            self.selected = True
            return choose_tool("begin_work", task_id=self.package)
        if not getattr(self, "changed", False):
            self.changed = True
            return choose_tool("replace_file", path="sample.py", old="value = 1", new="value = 5")
        return choose_tool("submit_integration")

    def control_dynamic(self, w, rt, result, strategy, root):
        obs = self.prepare(w, rt, strategy, root)
        emit = rt.emit

        def audit(actor, kind, data):
            if kind == "interface_error":
                print(actor, data, flush=True)
            return emit(actor, kind, data)

        rt.emit = audit
        for _ in range(12):
            rt.select_next()
            o = rt.step()
            r = o.get("response") or {}
            assert r.get("ok") or o.get("status") == "completed", str(o)[:650]
            if w.protocol()["terminal"]:
                break
            if o.get("status") == "completed":
                from proworksim.software_role_baseline_runtime_v141 import base

                base._sleep(rt, o["worker_id"], "completed", o)
            if (
                not self.resumed
                and team.B in set(rt.work_ended) | set(rt.stopped)
                and self.reported
            ):
                assert team.B in w.dynamic()["work"][self.package]["authors"]
                req = next(iter(w.audit_state()["requests"].values()))
                assert (
                    req["status"] == "pending" and "scope_status" in req and "file_scope" not in req
                )
                rec, _ = self.decide(w, rt, strategy, obs)
                self.resumed = True
                assert w._task(self.package)["owner"] == team.A
        assert self.resumed and w.protocol()["terminal"] == "DELIVERED", result
        assert "value = 5" in w._bundle(team.A)[2]["files"]["sample.py"]
        authors = w.dynamic()["work"][self.package]["authors"]
        assert set(authors) == {team.A, team.B}, authors
        local.dump(
            DEST / "handover.json",
            dict(
                operations=rec["completed"],
                authors=authors,
                private_edit_not_copied=True,
                blocker_retained=True,
                invalid_grant=False,
                terminal="DELIVERED",
            ),
        )


if __name__ == "__main__":
    DEST.mkdir(exist_ok=True)
    tools.install(local, 0, max_replicas=4)
    local.VERSION = "local-v330r2"
    local.configure("Q")
    dump = local.dump
    for key, scenario in (
        ("pair", Pair()),
        ("conflict", Conflict()),
        ("four", Four()),
        ("dynamic", AddFourth()),
        ("transfer", Takeover()),
    ):
        if len(sys.argv) > 1 and key not in sys.argv[1:]:
            continue

        def record(path, data):
            dump(DEST / (key + "-" + path.name), data)

        with patch.object(local, "dump", record):
            sdk.test("Q", submit=True, scenario=scenario)
        print("OK", key)
