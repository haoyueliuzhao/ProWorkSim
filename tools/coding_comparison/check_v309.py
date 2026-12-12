"""CPU-only: native delivery, fixed inputs, channel isolation and historical opportunity replay."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_v309 as run
from run_v309 import ARMS, GEN, DEST, PANEL, TASKS, old, mod
import check_v307 as fixture


def verify_receipts():
    ref = dict(object_id="one", version_id="v2")
    spec = run.scope(TASKS[0])

    def test(n, key):
        atom = spec[key]
        claim = dict(
            requirement_id="R1",
            check_path="public",
            public_input=atom["input"],
            expected_result=atom["expected"],
            oracle_verified=True,
            matched_nodes={"named": "passed"},
        )
        return dict(
            source_reference=ref,
            test_sequence=n,
            execution_status="PASSED",
            selected_files=["public"],
            requirement_claims=[claim],
        )

    one, two = test(1, "P1"), test(2, "P2")

    def level(rows):
        return mod.coverage(spec, ref, rows)["requirements"]["R1"]["status"]

    assert level([]) == "UNVERIFIED"
    assert level([dict(one, requirement_claims=[])]) == "UNVERIFIED"
    assert level([dict(one, source_reference=dict(ref, version_id="v1"))]) == "UNVERIFIED"
    assert (
        level(
            [
                dict(
                    one,
                    requirement_claims=[dict(one["requirement_claims"][0], oracle_verified=False)],
                )
            ]
        )
        == "UNVERIFIED"
    )
    assert level([one, one]) == "PARTIALLY_VERIFIED"
    assert level([one, two]) == "VERIFIED"
    assert level([one, dict(two, execution_status="FAILED")]) == "PARTIALLY_VERIFIED"
    assert (
        level(
            [
                one,
                two,
                dict(
                    two,
                    execution_status="FAILED",
                    requirement_claims=[
                        dict(two["requirement_claims"][0], check_status="matched_check_failed")
                    ],
                ),
            ]
        )
        == "PARTIALLY_VERIFIED"
    )
    return [
        "unmapped",
        "stale",
        "untrusted",
        "dedup",
        "partial",
        "complete",
        "failed",
        "contradiction",
    ]


def replay():
    states = sorted(
        GEN.with_name("osa-coordination-v308-1").glob("C/*/episode/decisions/*/state.json")
    )
    assert len(states) == 40
    totals = Counter()
    for path in states:
        state = old.read(path)
        raw = mod.native.packet(state)
        packet, feasible = mod.menu(state)
        totals["raw"] += len(raw["choices"])
        totals["empty_first_steps"] += sum(not v["first_steps"] for v in raw["choices"].values())
        totals["retained"] += len(feasible)
        assert set(packet["choices"]) == set(feasible)
        for k, product in feasible.items():
            assert any(
                "dynamic_status" in entry["tools"] and product["source"] in entry["sources"]
                for entry in raw["choices"][k]["first_steps"]
            )
        if path.name and old.read(path.parent / "decision.json")["status"] == "CHANGE":
            assert old.read(path.parent / "proposal.json")["choice"] in feasible
            totals["historical_changes_available"] += 1
    assert totals["empty_first_steps"] == 36
    return dict(states=len(states), **totals)


def response(phase, value):
    return dict(
        choices=[
            dict(
                message=dict(
                    tool_calls=[dict(function=dict(name=phase, arguments=json.dumps(value)))]
                )
            )
        ]
    )


def channels():
    state = old.read(
        next(GEN.with_name("osa-coordination-v308-1").glob("C/*/episode/decisions/*/state.json"))
    )
    world = SimpleNamespace(
        control=lambda: dict(version=4), available_workers=lambda: ["member_001", "member_002"]
    )
    runtime = SimpleNamespace(stopped=set(), work_ended=set())
    results = {}
    for arm in ARMS:
        phases = []
        f = mod.Factors(arm)

        def ask(wire, phase):
            phases.append(phase)
            if phase == "organization":
                return response(
                    phase,
                    dict(
                        choice="KEEP",
                        gap=mod.GAPS[0],
                        review=mod.TRIGGERS[0],
                        audit_reason="PRIVATE_AUDIT_SENTINEL",
                    ),
                )
            assert phase == "guidance" and "PRIVATE_AUDIT_SENTINEL" not in json.dumps(wire)
            return response(phase, dict(recipient="member_002", suggestion="TEST_GUIDANCE"))

        d, trace = f.assess(state, ask)
        assert "PRIVATE_AUDIT_SENTINEL" not in json.dumps(d)
        receipt = f.apply(world, runtime, state, d)
        assert receipt["version_after"] == 4 and not receipt["completed"]
        assert "optional_technical_guidance" not in f.project("member_001", {}, {})
        delivered = f.project("member_002", {}, {})
        assert ("TEST_GUIDANCE" in json.dumps(delivered)) == (arm in "BD")
        assert "optional_technical_guidance" not in f.project("member_002", {}, {})
        assert phases == [
            k
            for k, allowed in [("organization", arm in "CD"), ("guidance", arm in "BD")]
            if allowed
        ]
        results[arm] = phases
    f = mod.Factors("C")

    def redo(wire, phase):
        if phase == "organization":
            return response(phase, {"choice": "bogus"})
        key = wire["tools"][0]["function"]["parameters"]["properties"]["choice"]["enum"][2]
        return response(
            "organization",
            dict(
                choice=key,
                gap=mod.GAPS[2],
                review=mod.TRIGGERS[1],
                audit_reason="PRIVATE_AUDIT_SENTINEL",
            ),
        )

    d, trace = f.assess(state, redo)
    assert d["choice"] in state["candidates"] and "PRIVATE_AUDIT_SENTINEL" not in json.dumps(d)
    mod.native.compile_choice(state, d)
    assert len(trace) == 2
    return results


def main():
    results = dict(coverage_controls=verify_receipts(), channels=channels(), replay=replay())

    def check(actor, wire, arm):
        system = wire["messages"][0]["content"]
        assert mod.WORKER in system and "Active duties for " + actor in system
        assert mod.prior.pair.CONTEXT in wire["messages"][-1]["content"]
        assert "optional_technical_guidance" not in str(wire)
        assert "public_behavior_summary" in str(wire)

    def workflow(arm):
        return mod.workflow(mod.Factors(arm), run.scope(TASKS[0]))

    control = old.bind(
        fixture.control, mod=SimpleNamespace(workflow=workflow), graph=run.graph, check_wire=check
    )
    checks = {arm: control(arm) for arm in ARMS}
    assert all(c[0] == checks["A"][0] for c in checks.values())
    tools = {a: [old.identity(x["tools"]) for x in c[1]] for a, c in checks.items()}
    assert all(t == tools["A"] for t in tools.values())
    graphs = {}
    for r in old.read(PANEL)["rows"]:
        graph = run.graph(run.packet(r))
        graphs[r["instance_id"]] = old.identity(graph)
        old.freeze_file(DEST / "graphs" / (r["instance_id"] + ".json"), graph)
    old.save(
        DEST / "sdk.json",
        dict(
            passed=True,
            provider_calls=0,
            tools=tools,
            sources=run.source_hashes(),
            graphs=graphs,
            **results,
        ),
    )
    print(results, flush=True)


if __name__ == "__main__":
    main()
