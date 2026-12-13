"""Controlled interface checks on one real menu. Never use replay to replace a decision."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_team_v315 as run
from proworksim import software_decision_fields_v315_1 as revision

old = run.old


def check():
    path = sorted((run.GEN / "D" / run.TASKS[0] / "episode/decisions").glob("*/state.json"))[0]
    state = old.read(path)
    packet, products, _ = run.ctx.menu(state)
    change = next(iter(products))
    body = dict(choice=change, gap="unbalanced load", review="handoff outcome")
    text = json.dumps(body)
    examples = {
        "offered": (text, change),
        "keep": (json.dumps(dict(body, choice="KEEP")), "KEEP"),
        "abstain": (json.dumps(dict(body, choice="ABSTAIN")), "ABSTAIN"),
        "bare_reason": (text[:-1] + ', "audit_reason": invalid prose}', "INVALID"),
        "extra": (json.dumps(dict(body, extra=True)), "INVALID"),
        "duplicate": (text[:-1] + ', "choice":"KEEP"}', "INVALID"),
        "unknown": (json.dumps(dict(body, choice="made_up")), "INVALID"),
        "incomplete": (text[:-1], "INVALID"),
    }
    seen = {}
    for label, (reply, expected) in examples.items():

        def ask(wire, phase):
            spec = wire["tools"][0]["function"]["parameters"]
            assert set(spec["properties"]) == set(spec["required"]) == set(body)
            assert not spec["additionalProperties"]
            assert not set(spec["properties"]["choice"]["enum"]) - {
                "KEEP",
                "ABSTAIN",
                *packet["choices"],
            }
            return {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {"function": {"name": "activate_organization", "arguments": reply}}
                            ]
                        }
                    }
                ]
            }

        decision, trace = revision.Strategy(True).assess(
            state, lambda wire, phase: run.r.transport.send(ask, wire, phase)
        )
        assert decision["choice"] == expected
        if expected == change:
            run.ctx.native.compile_choice(state, decision)
        seen[label] = expected
    return dict(
        mode="synthetic responses on real menu; no API, no activation or rescoring",
        input=str(path.relative_to(old.ROOT)),
        sha256=old.digest(path),
        source=old.digest(Path(revision.__file__)),
        cases=seen,
    )


if __name__ == "__main__":
    result = check()
    old.save(run.DEST / "offline-decision-interface.json", result)
    print(result["cases"])
