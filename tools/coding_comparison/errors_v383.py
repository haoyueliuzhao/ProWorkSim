"""Explain field errors from the final answer, without repairing or promoting any draft."""

import json
from collections import Counter
from pydantic import ValidationError
from proworksim_coding.lesson_contract import Draft
from proworksim_coding.decision_contract import unique
from writer_v383 import ART, unpack, read, fixed


def invalid_fields(packet, reply):
    body = (reply["choices"][0]["message"].get("content") or "").strip()
    if body.startswith("```json") and body.endswith("```"):
        body = body[7:-3].strip()
    try:
        proposal = Draft.model_validate(json.loads(body, object_pairs_hook=unique))
    except ValidationError as exc:
        return dict(validation=[dict(path=list(e["loc"]), kind=e["type"]) for e in exc.errors()])
    b = packet["BEFORE"]
    missing = sorted(set(proposal.preconditions) - set(b["facts"]))
    return dict(
        missing_facts=missing,
        is_trigger_only=sorted(set(missing) & set(b["triggers"])),
        repeated_fact=len(set(proposal.preconditions)) < len(proposal.preconditions),
        unavailable_trigger=proposal.trigger if proposal.trigger not in b["triggers"] else None,
    )


def analyze():
    plan = read(ART / "plan.json")["calls"]
    out = {}
    summary = Counter()
    for record in read(ART / "writer.json")["records"].values():
        gate = record["gate"]
        if gate != "unavailable condition" and "validation error" not in gate:
            continue
        k = record["key"]
        p, _, res, _ = unpack(k, plan[k])
        out[k] = invalid_fields(p, res)
        if out[k].get("is_trigger_only"):
            summary[record["arm"]] += 1
    print(out)
    fixed(ART / "fields.json", dict(errors=out, trigger_as_fact=dict(summary)))


if __name__ == "__main__":
    analyze()
