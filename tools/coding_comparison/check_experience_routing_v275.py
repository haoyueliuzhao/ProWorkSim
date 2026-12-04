"""Check opening compilation and actual policy wire isolation before admitting real worker teams."""

from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_experience_panel_v275 import (
    ART,
    EXP,
    ROOT,
    read,
    save,
    load_library,
    managed,
    planning,
    opening,
    strategy_wire,
    admitted,
)
from prepare_initial_panel_v266 import digest


def main():
    lib = load_library()
    rows = read(ART / "intake.json")["rows"]
    sources = {r["task"]: r for r in read(ART / "source-receipts.json")}
    for row in rows:
        iid = row["instance_id"]
        p = read(ART / "inputs" / (iid + ".json"))
        assert digest(p) == sources[iid]["packet_hash"]
        baseline = opening.baseline(p)
        cards = lib.retrieve(p, opening=True, validate_resources=True)

        def ask(w, phase):
            plain = strategy_wire(w, [])
            exp = strategy_wire(w, cards)
            assert (
                plain["tools"] == exp["tools"] == w["tools"]
                and plain["messages"][0] == exp["messages"][0]
            )
            for wire, expected in ((plain, []), (exp, cards)):
                data = json.loads(wire["messages"][1]["content"])
                assert data.pop("organization_experience") == expected and data == p
            return {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "function": {
                                        "name": "submit_initial_graph",
                                        "arguments": json.dumps(baseline),
                                    }
                                }
                            ]
                        }
                    }
                ],
                "usage": {"total_tokens": 27},
            }

        bound = planning.build(p, ask)
        assert (
            bound["status"] == "compiled"
            and planning.planning_debit(
                dict(packet=p, graph=bound["opening"]["graph"], requests=bound["requests"])
            )
            == 27
        )
        for actor in (opening.A, opening.B):
            view = planning.member_brief(p, bound["opening"]["graph"], actor, 0)
            assert "organization_experience" not in view and all(
                c["rule_id"] not in json.dumps(view) for c in cards
            )
    path = next(
        (ROOT / "runs/coding-baselines-25-20261130/generation/osa-organization-v273").glob(
            "*/episode/decisions/*/state.json"
        )
    )
    state = read(path)
    wire = managed.policy.wire(state)
    cards = lib.retrieve(state, validate_resources=True)
    one = strategy_wire(wire, [])
    two = strategy_wire(wire, cards)
    assert (
        one["tools"] == two["tools"] == wire["tools"] and one["messages"][0] == two["messages"][0]
    )
    a = json.loads(one["messages"][1]["content"])
    b = json.loads(two["messages"][1]["content"])
    assert (
        a.pop("organization_experience") == []
        and b.pop("organization_experience") == cards
        and a == b
    )
    save(
        ART / "cpu-routing.json",
        dict(
            passed=True,
            opening_packets=len(rows),
            workers_per_synthetic_view=2,
            member_view_direct_experience_injections=0,
            native_strategy_wire_tested=True,
            synthetic_usage_debit=27,
            library=read(EXP / "results.json")["library_version"],
            worker_model_calls=0,
            worker_admission_at_check=admitted(),
        ),
    )


if __name__ == "__main__":
    main()
