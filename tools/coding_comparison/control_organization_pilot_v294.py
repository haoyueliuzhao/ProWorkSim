"""CPU controls reusing real public state, legal options and the proposal transport."""

from pathlib import Path
import gzip, json, sys
from tempfile import TemporaryDirectory
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_organization_pilot_v294 import select_cards, disposition_wire, former, frozen_keep
from organization_pilot_v294 import (
    DEST,
    FB,
    freeze,
    eligible_opening,
    cases,
    cards,
    opening,
    freeze_file,
)


def check():
    p = freeze()
    bank = cases()
    row = next(r for r in p["rows"] if r["instance_id"] == p["pilot"][1])
    pk = eligible_opening(row)
    design = opening.fixed(pk)
    design["members"].append(opening.C)
    design["packages"][0]["reviewer"] = opening.C
    design["schedule"] = [opening.C]
    design["newcomer"] = dict(
        distinct_work="Design an independent public entry test",
        recipient=opening.A,
        exit_condition="Transfer the test and record its result",
        reserved_tokens=131072,
    )
    _, ops = opening.compile_plan(pk, design)
    assert any(x["operation"] == "JOIN" for x in ops)
    with gzip.open(FB / "public-states.jsonl.gz", "rt") as f:
        states = {v["site"]: v["state"] for line in f if (v := json.loads(line))}
    checks = []

    def reply(name, fields):
        return dict(
            choices=[
                dict(
                    message=dict(
                        tool_calls=[dict(function=dict(name=name, arguments=json.dumps(fields)))]
                    )
                )
            ]
        )

    for pred in sorted((FB / "predictions").glob("*.json")):
        x = json.loads(pred.read_text())
        if "v292" not in x["roles"]:
            continue
        st = states[x["key"]]
        choices = cards(bank, "response", st, x["repo"])
        assert [v["choice"] for v in choices] == [v["choice"] for v in x["arms"]["R3"]["hits"]]
        assert all(v["id"] in {c["id"] for c in bank if c["repo"] != x["repo"]} for v in choices)
        checks.append(dict(site=x["key"], chosen=[c["choice"] for c in choices]))
    st = states[checks[0]["site"]]
    a = [dict(id="first"), dict(id="second")]
    tested = {}
    for mode, answer, n in [
        ("one", False, 1),
        ("two", False, 2),
        ("on_request", False, 1),
        ("on_request", True, 2),
    ]:
        seen = []

        def choose(wire, phase):
            seen.append(wire)
            assert '"id":"second"' not in wire["messages"][1]["content"]
            return reply(
                "activate_organization",
                dict(request_second=answer, reason="Need independent evidence"),
            )

        shown, trace = select_cards(
            mode, a, choose, "dynamic", "activate_organization", {"sample": "current"}
        )
        assert len(shown) == n and bool(seen) == (mode == "on_request")
        tested[mode + str(answer)] = n
    original = former.stream.managed.policy.wire(st)
    with TemporaryDirectory() as tmp:
        phases = []

        def ask(wire, phase):
            phases.append(phase)
            response = frozen_keep(st)
            response["choice"] = "GATHER_EVIDENCE" if len(phases) == 1 else "DEFER"
            if len(phases) == 2:
                assert "expanded_public_evidence" in json.loads(wire["messages"][-1]["content"])
            return reply("activate_organization", response)

        body = disposition_wire(deepcopy(original), "draft", st, ask, Path(tmp) / "reads")
        value = json.loads(body["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"])
        assert value["choice"] == "ABSTAIN" and len(phases) == 2
        former.stream.managed.policy.checked(st, frozen_keep(st))
    return dict(
        real_models=0,
        opening_three_member_join=ops,
        restored_rankings=checks,
        exposure_lengths=tested,
        evidence_read_phases=phases,
        interpretation="Synthetic SDK controls plus archived-state replay only. No new model score.",
    )


if __name__ == "__main__":
    v = check()
    freeze_file(DEST / "routing-and-membership-controls.json", v)
    print(len(v["restored_rankings"]))
