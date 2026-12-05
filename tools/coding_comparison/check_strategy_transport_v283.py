"""Validate the post-trial strategy response adapter against exact originals, without filling new branches."""

from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_organization_memory_v283 as study
from organization_learning_v280 import ROOT, GEN, read, save, identity
from proworksim.software_organization_decision_transport import strategy_response


class NewRequest(Exception):
    pass


def run():
    plan = read(study.OUT / "protocol.json")
    counts = Counter()
    rows = []
    negative = []
    all_phases = Counter()
    for row in plan["rows"]:
        if row["stage"] != "response":
            continue
        state = read(ROOT / row["input"])
        site = identity([study.SALT, "response", row["task"]])[:16]
        engine = study.old.managed.policy if "execution_access" in state else study.old.historical
        for arm in study.ARMS:
            old = read(study.OUT / "decisions" / arm / (site + ".json"))
            folder = GEN / "v283" / arm / site
            changed = []
            for f in folder.glob("*/api/*/response.json"):
                wire = read(f.with_name("request.json"))["payload"]["wire"]
                body = read(f)
                converted = strategy_response(wire, body)
                if converted is not body:
                    changed.append(f.parents[2].name)
                    all_phases[f.parents[2].name] += 1
                    if not negative:
                        for name in (
                            "truncated",
                            "duplicate_field",
                            "prefixed_comment",
                            "existing_tool",
                            "wrong_tool",
                            "bad_schema",
                        ):
                            bad = deepcopy(body)
                            req = deepcopy(wire)
                            msg = bad["choices"][0]["message"]
                            if name == "truncated":
                                bad["choices"][0]["finish_reason"] = "length"
                            elif name == "duplicate_field":
                                msg["content"] = '{"choice":"KEEP",' + msg["content"].strip()[1:]
                            elif name == "prefixed_comment":
                                msg["content"] = "Comment\n" + msg["content"]
                            elif name == "existing_tool":
                                msg["tool_calls"] = [
                                    dict(function=dict(name="different", arguments="{}"))
                                ]
                            elif name == "wrong_tool":
                                req["tools"][0]["function"]["name"] = "send_message"
                            else:
                                msg["content"] = '{"unsupported":true}'
                            if strategy_response(req, bad) is not bad:
                                raise ValueError("Invalid strategy response converted: " + name)
                            negative.append(name)

            def replay(wire, phase):
                files = list((folder / phase / "api").glob("*/response.json"))
                if len(files) != 1:
                    raise NewRequest(phase)
                expected = study.old.add_memories(wire, old["cards"])
                actual = read(files[0].with_name("request.json"))["payload"]["wire"]
                if identity(expected) != identity(actual):
                    raise NewRequest(phase)
                return strategy_response(wire, read(files[0]))

            try:
                proposal, trace = engine.assess(state, replay)
                engine.compile_choice(state, proposal)
                result = (
                    "controller_fallback"
                    if any(v.get("phase") == "controller_abstention" for v in trace)
                    else "valid"
                )
            except NewRequest as e:
                result = "requires_new_" + str(e)
            counts[old["status"] + " -> " + result] += 1
            rows.append(
                dict(
                    site=site,
                    arm=arm,
                    unaltered_original=old["status"],
                    replayed=result,
                    source_channels_recovered=sorted(changed),
                )
            )
    save(
        study.OUT / "strategy-transport-replay.json",
        dict(
            paid_calls=0,
            native_decisions=len(rows),
            original_phases_recovered=all_phases,
            results=counts,
            negative_controls=negative,
            rows=rows,
            limitation="Only phases with the identical paid request and response are replayed. A newly necessary critic or repair remains unobserved. No historical score changed.",
        ),
    )


if __name__ == "__main__":
    run()
