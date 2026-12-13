"""Offline gate for a new campaign. Replay raw first replies, never apply historical patches."""

from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_v315_2 as run
import check_team_v311 as fixture

old = run.old
base = run.base
mid = run.mid
transport = base.r.transport
TOOL = "activate_organization"


def reply(body, name=TOOL):
    text = body if isinstance(body, str) else json.dumps(body)
    return {
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {"tool_calls": [{"function": {"name": name, "arguments": text}}]},
            }
        ]
    }


def assess(state, answers):
    sent = []

    def mock(wire, phase):
        spec = wire["tools"][0]["function"]
        assert spec["name"] == TOOL
        schema = spec["parameters"]
        assert list(schema["properties"]) == schema["required"] == list(mid.FIELDS)
        assert not schema["additionalProperties"]
        assert phase == ("organization_repair" if sent else "organization")
        sent.append(wire)
        return answers[len(sent) - 1]

    choice, trace = run.policy.Strategy(True).assess(state, lambda w, p: transport.send(mock, w, p))
    assert len(sent) <= 2
    return choice, trace, sent


def controls(state):
    _, options, _ = base.ctx.menu(state)
    key = next(iter(options))
    legal = dict(choice=key, gap="unbalanced load", review="handoff outcome")
    change = reply(legal)
    keep = reply(dict(legal, choice="KEEP"))
    bad = reply(json.dumps(legal)[:-1] + ', "audit_reason": unquoted prose}')
    duplicate = reply(json.dumps(legal)[:-1] + ', "choice":"KEEP"}')
    fake = {
        "choices": [{"message": {"content": "<tool_call>" + json.dumps(legal) + "</tool_call>"}}]
    }
    cases = [
        ("valid", change, None, key, None),
        ("keep", keep, None, "KEEP", None),
        ("abstain", reply(dict(legal, choice="ABSTAIN")), None, "ABSTAIN", None),
        ("confirm", bad, change, key, "confirm"),
        ("reject_switched_choice", bad, keep, "INVALID", "confirm"),
        (
            "reject_switched_review",
            bad,
            reply(dict(legal, review="access changes")),
            "INVALID",
            "confirm",
        ),
        ("reject_switched_gap", bad, reply(dict(legal, gap="uncertain")), "INVALID", "confirm"),
        ("malformed_twice", bad, bad, "INVALID", "confirm"),
        ("extra", reply(dict(legal, extra=True)), change, key, "confirm"),
        ("enum_mixup", reply(dict(legal, gap="duty fulfilled")), change, key, "repair_fields"),
        ("missing", reply(dict(choice=key)), keep, "INVALID", "repair_fields"),
        ("no_function", fake, change, key, "new_decision"),
        ("wrong_tool", reply(legal, "other"), fake, "INVALID", "new_decision"),
        ("duplicate", duplicate, duplicate, "INVALID", "new_decision"),
        ("illegal_id", reply(dict(legal, choice="forged")), fake, "INVALID", "new_decision"),
        ("incomplete", reply('{"choice":'), fake, "INVALID", "new_decision"),
    ]
    results = {}
    for label, first, second, expected, mode in cases:
        decision, trace, wires = assess(state, [first, second])
        assert decision["choice"] == expected, label
        assert len(wires) == (2 if mode else 1)
        if mode:
            data = json.loads(wires[1]["messages"][-1]["content"])
            assert data["repair"]["mode"] == mode and trace[1]["mode"] == mode
            if mode == "confirm":
                assert "choices" not in data and data["repair"]["locked"] == legal
            for k, v in data["repair"]["locked"].items():
                assert wires[1]["tools"][0]["function"]["parameters"]["properties"][k]["enum"] == [
                    v
                ]
        if expected == "INVALID":
            assert decision == dict(choice="INVALID")
            world = SimpleNamespace(control=lambda: {"version": 17})
            rec = run.policy.Strategy(True).apply(world, None, state, decision)
            assert (
                rec["status"] == "invalid_decision"
                and not rec["completed"]
                and rec["version_before"] == rec["version_after"] == 17
            )
        results[label] = dict(choice=expected, retry=mode)

    def interrupted(wire, phase):
        raise TimeoutError(phase)

    try:
        run.policy.Strategy(True).assess(state, interrupted)
    except TimeoutError as ex:
        assert str(ex) == "organization"
    else:
        raise AssertionError("Swallowed transport failure")
    results["transport"] = "propagated"
    return results


def sdk():
    """Run one genuine owner transition in a disposable SDK fixture with scripted replies."""
    seen = []

    def send(simulated, wire, phase):
        def mock(payload, kind):
            seen.append(kind)
            response = simulated(payload, kind)
            call = response["choices"][0]["message"]["tool_calls"][0]["function"]
            data = json.loads(call["arguments"])
            data.pop("audit_reason")
            # Force the confirmation path before the SDK can change the owner.
            if len(seen) == 1:
                return reply(json.dumps(data)[:-1] + ', "audit_reason": bare}')
            assert json.loads(payload["messages"][-1]["content"])["repair"]["locked"] == data
            return reply(data)

        return transport.send(mock, wire, phase)

    layer = SimpleNamespace(**{**vars(base.r), "transport": SimpleNamespace(send=send)})
    team = SimpleNamespace(**{**vars(run.policy), "WORKER": base.ctx.CORE, "menu": base.ctx.menu})
    sdk_run = SimpleNamespace(
        observer=run.observer, multi_observer=run.multi_observer, scope=base.scope
    )
    with TemporaryDirectory() as folder:
        test = old.bind(
            fixture.sdk, team=team, run=sdk_run, TASKS=base.TASKS, GEN=Path(folder), r=layer
        )
        result = test("D", fixture.choose("parallel_implementation", scope="R2"), True)
    assert seen == ["organization", "organization_repair"] and result["transfer"]
    return result


def replay():
    prior = old.read(base.DEST / "decision-format-audit.json")
    counts = Counter()
    rows = []
    sample = None
    for row in prior["rows"]:
        task = row["task"]
        ep = base.GEN / "D" / task / "episode"
        records = row["attempts"]
        if not records:
            continue
        state = old.read(ep / "decisions" / f"{row['step']:04d}" / "state.json")
        if sample is None:
            sample = state
        orig = old.read(ep / "osa-api" / records[0]["request"] / "http_response.raw")
        evidence = {}

        def mock(wire, phase):
            fields = wire["tools"][0]["function"]["parameters"]["properties"]
            if phase == "organization":
                original = old.read(ep / "osa-api" / records[0]["request"] / "http_request.raw")
                original_fields = original["tools"][0]["function"]["parameters"]["properties"]
                assert all(fields[k]["enum"] == original_fields[k]["enum"] for k in mid.FIELDS)
                return orig
            correction = json.loads(wire["messages"][-1]["content"])["repair"]
            evidence.update(correction)
            for k, v in correction["locked"].items():
                assert fields[k]["enum"] == [v]
            if correction["mode"] == "confirm":
                assert correction["locked"]["choice"] == records[0]["diagnostic_choice"]
                return reply(correction["locked"])
            # A text imitation has no authoritative proposal. No synthetic replacement.
            return orig

        decision, trace = run.policy.Strategy(True).assess(
            state, lambda w, p: transport.send(mock, w, p)
        )
        assert trace[0]["error"] and evidence
        mode = evidence["mode"]
        counts[mode] += 1
        if mode == "confirm":
            key = decision["choice"]
            assert key == records[0]["diagnostic_choice"]
            if key not in ("KEEP", "ABSTAIN"):
                base.ctx.native.compile_choice(state, decision)
                counts["synthetic_change_compiled"] += 1
        else:
            assert decision["choice"] == "INVALID"
        # Isolate schema compatibility from the retry simulation above.
        if not records[-1]["error"]:
            sent = old.read(ep / "osa-api" / records[-1]["request"] / "http_response.raw")
            parsed = json.loads(
                sent["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
            )
            clean = {k: parsed[k] for k in mid.FIELDS}
            converted, _, wires = assess(state, [reply(clean)])
            assert len(wires) == 1 and converted["choice"] == records[-1]["diagnostic_choice"]
            counts["historical_valid_core_preserved"] += 1
        switched = row.get("same_choice") is False
        if switched:
            other = reply(dict(evidence["locked"], choice=records[1]["diagnostic_choice"]))
            result, log, _ = assess(state, [orig, other])
            assert result == dict(choice="INVALID") and log[1]["error"] == "locked_value_mismatch"
            counts["switches_blocked"] += 1
        rows.append(
            dict(
                task=task,
                step=row["step"],
                prior=row["status"],
                mode=mode,
                synthetic_confirmation=mode == "confirm",
                switch_tested=switched,
            )
        )
    assert len(rows) == prior["summary"]["model_opportunities"]
    assert counts["switches_blocked"] == prior["summary"]["retry_choice_agreement"]["False"]
    return dict(counts=counts, rows=rows), sample


def main():
    tested, sample = replay()
    tests = controls(sample)
    result = sdk()
    entry = run.runner({"cash_ceiling": 0}).__globals__
    assert (
        entry["policy"].Strategy is mid.Strategy and entry["ORG"].workflow is base.worker.workflow
    )
    assert entry["GEN"] != base.GEN and entry["PLAN"] != base.PLAN
    run.DEST.mkdir(exist_ok=True)
    old.save(
        run.CHECK,
        dict(
            passed=True,
            api_calls=0,
            sources=run.sources(),
            controls=tests,
            sdk=result,
            scope="Recorded first responses followed by synthetic confirmations and switch tests. No estimates of model compliance, new actions on real tasks or corrected scores.",
            replay=tested,
        ),
    )
    check_plan = run.protocol(dict(opening_nanoyuan=0, available_nanoyuan=0, cash_ceiling=0))
    assert check_plan["prompts"]["mid"] == mid.UPDATE and check_plan["version"] == run.V
    print(tested["counts"], len(tests), result["transfer"])


if __name__ == "__main__":
    main()
