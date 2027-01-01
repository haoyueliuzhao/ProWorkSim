"""Invariant checks on the controlled probes, with no model invocation."""

import json
from pathlib import Path
import pytest


@pytest.fixture
def modules(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[1] / "tools/coding_comparison")
    )
    import plan_v382
    import policy_v382
    import writer_v382

    return plan_v382, policy_v382, writer_v382


def test_context_equivalence(modules):
    m, _, _ = modules
    if not (m.CACHE / "requests").is_dir():
        pytest.skip("Requires the local historical request archive")
    plan = m.read(m.ART / "plan.json")["calls"]
    assert len(plan) == 292
    same = 0
    for i in range(1, 31):
        q = f"Z{i:02}"
        for s in "12":
            row = [plan[q + s + k] for k in "BAQF"]
            assert len({v["seed"] for v in row}) == 1
            b, a, c, f = [m.read(m.CACHE / f"requests/{q}{s}{k}.json") for k in "BAQF"]
            assert len({m.digest(x["tools"]) for x in [a, b, c, f]}) == 1
            if not row[1]["ids"]:
                assert a == b == c == f
                same += 1
            else:

                def user(obj):
                    return json.loads(obj["messages"][1]["content"])

                assert (
                    user(a) == user(f)
                    and list(user(f))[0] == "experience"
                    and list(user(a))[-1] == "experience"
                )
                assert "experience" not in user(b)
                assert user(c)["experience"] == [
                    {k: v for k, v in z.items() if k != "action"} for z in user(a)["experience"]
                ]
                assert len(set(x["sha"] for x in row)) == 4
    assert same == 10


def test_prompt_and_facts(modules):
    m, _, _ = modules
    if not (m.CACHE / "requests").is_dir():
        pytest.skip("Requires the local historical request archive")
    plan = m.read(m.ART / "plan.json")["calls"]
    for k, t in plan.items():
        if t["kind"] != "writer" or t["arm"] != "R":
            continue
        before, after = [m.read(m.CACHE / f"requests/{k[:-1]}{g}.json") for g in "CR"]
        assert (
            before["messages"][-1] == after["messages"][-1]
            and before["max_tokens"] == after["max_tokens"] == 8192
        )
        assert [z["role"] for z in after["messages"]] == [
            "system",
            "user",
            "assistant",
            "user",
            "assistant",
            "user",
            "assistant",
            "user",
        ]
        for z in after["messages"][2:-1:2]:
            assert "output" not in json.loads(z["content"])
        assert plan[k[:-1] + "C"]["thinking"] == t["thinking"] == 4096


def test_distinguish_no_answer_from_abstention(modules):
    _, _, m = modules
    for finish, text, expected in [
        ("length", "null", "truncated"),
        ("stop", "null", "abstain"),
        ("stop", "", "invalid_json"),
        ("stop", '{"output":null}', "wrapper"),
        ("stop", '{"x":1,"x":2}', "invalid_json"),
    ]:
        reply = dict(choices=[dict(finish_reason=finish, message=dict(content=text))])
        assert m.contract(reply, {}, {})[0] == expected


def test_scope_and_denominator(modules):
    _, m, _ = modules
    s = dict(
        members={
            "A": {"status": "active"},
            "B": {"status": "active", "task": {"focus": "boundary", "input_case": "R2"}},
        }
    )
    args = {
        "assignments": [
            {"job": "boundary", "input_case": "R2"},
            {"job": "cause", "input_case": "R2"},
        ]
    }
    assert m.proposals(dict(operation="ADD_MEMBER", arguments=args), s) == [("cause", "R2")]
    assert not m.proposals(None, s)
    rows = {
        f"Z01{seed}{arm}": dict(
            valid=int(arm == "B" or seed == "1"),
            new_scope=int(arm == "B"),
            status="test",
            proposal=None,
        )
        for seed in "12"
        for arm in "AB"
    }
    d = m.contrast(["Z01"], rows, "A", "B")
    assert (
        d["mean_delta"] == -1 and d["pairs"]["both_valid"] == 1 and d["windows"]["both_down"] == 1
    )
