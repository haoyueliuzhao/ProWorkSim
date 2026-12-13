"""No provider calls. Exercise real rosters, controller activation and SDK message construction."""

import sys, json
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_v311 as run
from run_team_v311 import old, r, team, GEN, DEST, TASKS, PANEL
from check_adaptation_pilot_entry import fixture, Signals
from initial_budget_v266 import create, usage


def choose(duty, third="none", scope="both"):
    return dict(
        duty=duty,
        scope=scope,
        third=third,
        first=team.PEER,
        audit_reason={k: "NOT_FOR_WORKERS" for k in team.FIELDS},
    )


def sdk(arm, selection=None, change=False):
    strategy = team.Strategy(arm == "D")
    strategy.solo = arm == "S"
    stack = team.workflow(strategy, run.scope(TASKS[0]))
    touched = []

    def action(actor, wire):
        txt = json.dumps(wire)
        assert "NOT_FOR_WORKERS" not in txt and team.WORKER in wire["messages"][0]["content"]
        assert "optional_technical_guidance" not in txt
        assert ("validation_scope" in txt) if actor == team.SIGNER else True
        touched.append((actor, [t["function"]["name"] for t in wire["tools"]]))
        return "list_files", {}

    def exercise(w, rt, root):
        rows = [dict(id=k, exact_public_quote=k) for k in w.dynamic()["work"]["work_root"]["scope"]]
        pk = dict(
            task=TASKS[0],
            issue="fixture",
            obligations=rows,
            confirmed_prerequisites=[],
            code=[],
            relations=[],
            candidate_member={"eligible": True},
            team_tokens=5000000,
            base_commit="fixture",
        )
        seed = None if arm == "S" else r.base.graph(pk)
        if selection:
            seed = team.construct(pk, seed, selection)
        trail = r.pilot.VersionTrail(root)
        trail.ada_candidates = []
        obs = run.observer(trail, pk, dict(status="fixture", graph=seed, tokens=0), arm)(
            None, "coverage", "O2" if strategy.organize else "K"
        )
        sig = Signals()
        obs.attach(
            w,
            rt,
            dict(instance_id=pk["task"], requirements=rows),
            root,
            sig,
            dict(
                instance_id=pk["task"], problem_statement=pk["issue"], base_commit=pk["base_commit"]
            ),
        )
        before = team.native.snapshot(w)
        expected = seed["members"] if seed else [team.SIGNER]
        assert set(w.live_members()) == set(expected)
        if selection:
            for q in seed["packages"]:
                assert before["work"][q["id"]]["owner"] == q["owner"]
        results = {}
        for _ in range(6):
            rt.select_next()
            outcome = rt.step()
            assert outcome["response"]["ok"]
            facts = obs.observe(outcome, sig.observe(w, rt.opportunities, outcome))
            if not strategy.organize:
                assert not facts
            if {t[0] for t in touched} == set(expected):
                break
        assert {t[0] for t in touched} == set(expected)
        if change:
            fit = obs.fit.update(
                before,
                rt.opportunities,
                outcome,
                None,
                dict(type="workload", reason="wait"),
                ["waiting"],
                [],
            )
            assert fit
            raw = dict(coverage=obs.envelope("organization_fit"), trigger=fit, event_id=fit["id"])

            def state():
                s = team.native.public_state(w, rt, raw, "O-DYNAMIC")
                s["exit_risks"] = {m: team.exit_risks(w, m) for m in s["execution_access"]}
                return team.extend_state(w, rt, s, "O-DYNAMIC")

            s = state()
            packet, options, _ = team.menu(s)
            choices = packet["choices"]
            key = next((k for k, c in choices.items() if "predecessor" in c["artifact"]), None)
            assert key, [
                (k, v["artifact"])
                for k, v in s["candidates"].items()
                if "predecessor" in v["artifact"]
            ]

            def simulated(wire, phase):
                data = dict(
                    choice=key,
                    gap="unbalanced load",
                    review=team.shared.TRIGGERS[0],
                    audit_reason=choose("bounded_confirmation")["audit_reason"],
                )
                return dict(
                    choices=[
                        dict(
                            message=dict(
                                tool_calls=[
                                    dict(
                                        function=dict(
                                            name="activate_organization", arguments=json.dumps(data)
                                        )
                                    )
                                ]
                            )
                        )
                    ]
                )

            proposal, _ = strategy.assess(
                s, lambda wire, phase: r.transport.send(simulated, wire, phase)
            )
            assert proposal["choice"] == key
            rec = strategy.apply(w, rt, s, proposal)
            assert rec["status"] == "CHANGE"
            after = team.native.snapshot(w)
            tid = choices[key]["operations"][0]["task"]
            assert (
                before["work"][tid]["owner"]
                != after["work"][tid]["owner"]
                == choices[key]["producer"]
            )
            results["transfer"] = rec["completed"]
        return dict(
            members=expected, graph=old.identity(seed), tools=old.identity(touched[0][1]), **results
        )

    with TemporaryDirectory(dir=GEN) as tmp:
        root = Path(tmp)
        original = run.observer
        with_observer = old.bind(
            original, GEN=root, multi_observer=old.bind(run.multi_observer, GEN=root)
        )
        (root / arm / TASKS[0] / "episode").mkdir(parents=True)
        from unittest.mock import patch

        with patch.object(run, "observer", with_observer):
            return old.bind(fixture.exercise, install=stack.install)(
                root,
                graph_control=exercise,
                scripted_action=action,
                execution_factory=stack.Execution,
                organization_id="S1" if arm == "S" else "FREE2",
            )


def check():
    panel = old.read(PANEL)
    with TemporaryDirectory(dir=GEN) as tmp:
        db = Path(tmp) / "local.sqlite"
        create(db)
        row = panel["rows"][0]
        meter = run.Account(row, "local", 100000, path=db, cash_limit=run.CAP, version=run.V)
        meter.reserve(meter.slot, "check", 2000)
        assert usage(row["instance_id"], "local", path=db)["pending"]["tokens"] == 2000
        meter.http_error("check")
    ref = {"object_id": "a", "version_id": "v3"}
    tests = [
        dict(
            source_reference={"object_id": "a", "version_id": "v1"},
            test_sequence=1,
            execution_status="PASSED",
        ),
        dict(
            source_reference={"object_id": "b", "version_id": "v3"},
            test_sequence=2,
            execution_status="PASSED",
        ),
    ]
    assert not team.validation_scope(ref, ["a"], tests)["exact_receipts"]
    tests.append(dict(source_reference=ref, test_sequence=3, execution_status="FAILED"))
    assert team.validation_scope(ref, ["a"], tests)["last_result"] == "FAILED"
    for row in panel["rows"]:
        pk = run.packet(row)
        r.validate_payload(run.start_wire(pk), {"activate_organization"})
        for duty in team.DUTIES:
            for third in team.OPTIONAL:
                sel = choose(duty, third, "R2" if duty == "parallel_implementation" else "both")
                team.construct(pk, r.base.graph(pk), sel)
    checks = {}
    for name, arm, sel, dynamic in [
        ("single", "S", None, False),
        ("fixed", "K", None, False),
        ("delegated", "I", choose("partner_implements"), False),
        ("split", "I", choose("parallel_implementation", scope="R2"), False),
        ("third", "I", choose("integration_check", "requirements"), False),
        ("transfer", "D", choose("parallel_implementation", scope="R2"), True),
    ]:
        checks[name] = sdk(arm, sel, dynamic)
        print(name, "passed", flush=True)
    assert checks["split"]["graph"] == checks["transfer"]["graph"]
    assert len({c["tools"] for k, c in checks.items() if k != "single"}) == 1
    old.save(
        DEST / "checks.json",
        dict(
            passed=True,
            api_calls=0,
            controls=checks,
            panel=old.digest(PANEL),
            sources=run.sources(),
            tests=[
                "exact source vs baseline and other object",
                "roles and roster",
                "real ownership transfer",
                "reserved cash release",
                "no audit text to worker",
            ],
        ),
    )


if __name__ == "__main__":
    check()
