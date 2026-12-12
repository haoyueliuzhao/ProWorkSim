"""Native, zero-provider checks on the real observer, backend and SDK before dispatch."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import itertools

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_adaptive_v309 as r
from run_adaptive_v309 import old, pilot, base, policy as m, ORG, DEST, TASKS, GEN, PANEL
from check_adaptation_pilot_entry import fixture, Signals
from proworksim.software_organization_api_v204 import Backend


def pick(third):
    return dict(
        duty="boundary", scope="both", first=m.PEER, third=third, audit_reason="SECRET_CANARY"
    )


def sdk(arm, third, after_control=None):
    touched = []
    strategy = m.Strategy(arm == m.DYNAMIC)
    stack = ORG.workflow(strategy, r.scope(TASKS[0]))

    def action(actor, wire):
        text = json.dumps(wire)
        assert "optional_technical_guidance" not in text and "SECRET_CANARY" not in text
        assert ORG.WORKER in wire["messages"][0]["content"]
        touched.append([actor, old.identity([t["function"]["name"] for t in wire["tools"]])])
        return ("list_files", {})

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
        seed = base.graph(pk)
        if arm != m.FIXED:
            seed = m.construct(pk, seed, pick(third))
        trail = pilot.VersionTrail(root)
        trail.ada_candidates = []
        obs = r.observer(trail, pk, dict(status="fixture", graph=seed, tokens=0), arm)(
            None, "coverage", "O2" if strategy.organize else "K"
        )
        signals = Signals()
        obs.attach(
            w,
            rt,
            dict(instance_id=pk["task"], requirements=rows),
            root,
            signals,
            dict(
                instance_id=pk["task"], problem_statement=pk["issue"], base_commit=pk["base_commit"]
            ),
        )
        after = ORG.native.snapshot(w)
        for _ in range(5):
            rt.select_next()
            o = rt.step()
            assert o["response"]["ok"]
            facts = obs.observe(o, signals.observe(w, rt.opportunities, o))
            if not strategy.organize:
                assert not facts
            if set(v[0] for v in touched) == set(seed["members"]):
                break
        assert set(v[0] for v in touched) == set(seed["members"])
        assert old.read(root / "opening-contract.json")["plan"] == old.identity(seed)
        if strategy.organize:
            facts = obs.fold(dict(id="cpu", type="workload", reason="wait"))
            assert facts == {}
            fit = obs.fit.update(
                ORG.native.snapshot(w),
                rt.opportunities,
                o,
                None,
                dict(type="workload", reason="wait"),
                ["waiting"],
                [],
            )
            assert fit
            raw = dict(coverage=obs.envelope("organization_fit"), trigger=fit, event_id=fit["id"])
            st = ORG.native.public_state(w, rt, raw, "O-DYNAMIC")
            packet, products, _ = m.legal_menu(st)
            assert packet["project"]["trigger"]["id"] == fit["id"]
            assert products

            def simulated(wire, phase):
                assert wire["tools"][0]["function"]["name"] == "activate_organization"
                return dict(
                    choices=[
                        dict(
                            message=dict(
                                tool_calls=[
                                    dict(
                                        function=dict(
                                            name="activate_organization",
                                            arguments=json.dumps(
                                                dict(
                                                    choice="KEEP",
                                                    gap="adequate",
                                                    review=m.shared.TRIGGERS[0],
                                                    audit_reason="SECRET_CANARY",
                                                )
                                            ),
                                        )
                                    )
                                ]
                            )
                        )
                    ]
                )

            p, _ = strategy.assess(st, lambda wire, phase: r.transport.send(simulated, wire, phase))
            before = ORG.native.snapshot(w)
            rec = strategy.apply(w, rt, st, p)
            assert (
                ORG.native.snapshot(w) == before
                and rec["status"] == "KEEP"
                and "SECRET_CANARY" not in json.dumps(p)
            )
            obs.feedback(raw, rec, p)
            assert st["decision_key"] not in w.audit_state()["patch_journal"]
        if after_control:
            after_control(w, rt, strategy, raw)
        return dict(
            members=after["members"],
            version=after["version"],
            opening=old.identity(seed),
            actual=touched,
        )

    with TemporaryDirectory() as tmp:
        return old.bind(fixture.exercise, install=stack.install)(
            Path(tmp),
            graph_control=exercise,
            scripted_action=action,
            execution_factory=stack.Execution,
        )


def check():
    checks = {}
    for arm, t in [
        (m.FIXED, "none"),
        (m.INITIAL, "compatibility"),
        (m.DYNAMIC, "compatibility"),
        (m.INITIAL, "requirements"),
    ]:
        checks[arm + "-" + t] = sdk(arm, t)
    assert (
        checks[m.INITIAL + "-compatibility"]["opening"]
        == checks[m.DYNAMIC + "-compatibility"]["opening"]
    )
    rows = old.read(PANEL)["rows"]
    combinations = 0
    for row in rows:
        pk = r.packet(row)
        r.validate_payload(r.start_wire(pk), {"activate_organization"})
        for duty, first, scope, third in itertools.product(
            m.DUTIES, [m.PEER, m.SIGNER], ["both", "R1", "R2"], m.OPTIONAL
        ):
            g = m.construct(
                pk,
                base.graph(pk),
                dict(
                    duty=duty, first=first, scope=scope, third=third, audit_reason="SECRET_CANARY"
                ),
            )
            assert "SECRET_CANARY" not in json.dumps(g)
            combinations += 1
    old_states = list(
        p.with_name("state.json")
        for p in GEN.with_name("osa-factorial-v309-r2").glob(
            "D/*/episode/decisions/*/decision.json"
        )
    )
    filtered = 0
    for f in old_states:
        rec = old.read(f.parent / "decision.json")
        if "Cannot change dependency" in rec.get("error", ""):
            st = old.read(f)
            _, products, removed = m.legal_menu(st)
            k = old.read(f.parent / "proposal.json")["choice"]
            assert k in removed and k not in products
            filtered += 1
    assert filtered >= 2

    class Stop(Exception):
        pass

    def block(*args):
        raise Stop

    M = pilot.former.stream.managed.runtime.first.M
    assert M.Backend is Backend
    path = old.ROOT / "runs/software-benchmark-v055/tokenizer-r1/manifest.json"
    counter = M.OfficialDeepSeekCounter(path, manifest_sha256=old.digest(path))
    with TemporaryDirectory() as tmp:
        backend = Backend(
            tmp, SimpleNamespace(reserve=block), "cpu", counter, None, {"activate_organization"}
        )

        def probe(wire, phase):
            try:
                backend.post(
                    "/chat/completions",
                    dict(team_slot_id="cpu", member_id=m.SIGNER, usage_id="agent", wire=wire),
                )
            except Stop:
                return
            raise AssertionError("Unexpected network")

        for row in rows:
            probe(r.start_wire(r.packet(row)), "start")
        state = old.read(old_states[0])

        def capture(wire, phase):
            probe(wire, phase)
            return dict(choices=[dict(message=dict(tool_calls=[]))])

        p, trace = m.Strategy(True).assess(state, lambda w, h: r.transport.send(capture, w, h))
        assert p["choice"] == "ABSTAIN" and trace[-1]["phase"] == "controller_abstention"
    graph = old.read(old_states[0])["organization_graph"]
    sensor = m.Fit()
    o = dict(
        worker_id=m.PEER,
        decision=dict(action="read_file", arguments={"path": "p"}),
        response=dict(ok=True),
    )
    assert sensor.update(graph, 1, o, None, None, [], []) is None
    assert sensor.update(graph, 2, dict(o, worker_id=m.SIGNER), None, None, [], [])
    ev = dict(kind="claim", producer=m.PEER, id="E3", hypothesis="unverified")
    signal = dict(type="incident", reason="repeat")
    fit = sensor.update(graph, 3, o, ev, signal, [], [4])
    assert len(fit["possible_gaps"]) >= 2 and fit["coordination"]["latest"][0]["id"] == "E3"
    assert not sensor.update(graph, 4, o, dict(ev, id="E4"), signal, [], [4])
    old.save(
        DEST / "sdk.json",
        dict(
            passed=True,
            sources=r.check_sources(),
            panel=old.digest(PANEL),
            physical_calls=0,
            sdk=checks,
            compiled_openings=combinations,
            filtered_dependency_incidents=filtered,
            checks=[
                "actual_backend_before_reservation",
                "single_fit_for_incident_and_claim",
                "same_observation_dedup",
                "overlap_without_failure",
                "silent_keep",
                "malformed_fallback",
                "no_free_text_projection",
            ],
        ),
    )
    print("PASS", combinations, filtered)


if __name__ == "__main__":
    check()
