"""Read the first four v353 opening checkpoints. No model or worker execution."""

import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from jsonschema import Draft7Validator

from proworksim_coding.adaptive import compile_answer, tools
from proworksim_coding.coordination import edges
from proworksim_coding.temporal import Timeline


def read(path):
    return json.loads(path.read_bytes())


def compile_once(task, answer, replacement=None):
    trial = deepcopy(answer)
    if replacement is not None:
        trial["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = json.dumps(
            replacement
        )
    try:
        return compile_answer(trial, Timeline(task), [])["plan"], None
    except (ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
        return None, str(exc)[:400]


def replay(task, request, answer, event):
    choice = answer["choices"][0]
    usage = answer["usage"]
    calls = choice["message"].get("tool_calls") or []
    assert request["tools"] == tools(Timeline(task), [])
    _, error = compile_once(task, answer)
    assert error and error == event["reason"]
    row = dict(
        attempt=event["attempt"],
        request_id=event["request"],
        finish=choice["finish_reason"],
        input=usage["prompt_tokens"],
        output=usage["completion_tokens"],
        reasoning=usage["completion_tokens_details"]["reasoning_tokens"],
        calls=len(calls),
        original_error=error,
    )
    if not calls:
        row["failure"] = choice["finish_reason"]
        return row
    (call,) = calls
    assert call["function"]["name"] == "BUILD"
    data = json.loads(call["function"]["arguments"])
    schema = request["tools"][0]["function"]["parameters"]
    row["build"] = data
    row["schema_errors"] = [
        dict(path=list(e.path), rule=e.validator) for e in Draft7Validator(schema).iter_errors(data)
    ]
    if not isinstance(data.get("team"), list):
        row["failure"] = "team_type"
        return row
    trial = deepcopy(data)
    members = {p["member"] for p in trial["team"]}
    row["integrator_absent"] = trial["integrator"] not in members
    row["invalid_producers"] = [
        [p["member"], e["producer"]]
        for p in trial["team"]
        for e in p.get("needs", [])
        if e["producer"] not in members - {p["member"]}
    ]
    removed = []
    for p in trial["team"]:
        if "contacts" not in p:
            continue
        allowed = members - {p["member"]}
        removed.extend([p["member"], m] for m in p["contacts"] if m not in allowed)
        p["contacts"] = [m for m in p["contacts"] if m in allowed]
    row["removed_contacts"] = removed
    plan, residual = compile_once(task, answer, trial)
    row["contact_filter"] = dict(accepted=bool(plan), error=residual)
    if plan:
        row["failure"] = "contacts_only"
        stripped = deepcopy(trial)
        for p in stripped["team"]:
            p.pop("contacts", None)
        stripped_plan, why = compile_once(task, answer, stripped)
        row["all_contacts_omitted"] = dict(
            accepted=bool(stripped_plan),
            error=why,
            lost_effective_edges=sorted(edges(plan) - edges(stripped_plan))
            if stripped_plan
            else None,
        )
    elif row["schema_errors"]:
        row["failure"] = "schema_" + str(row["schema_errors"][0]["path"][2])
    else:
        row["failure"] = error.partition(":")[0]
    return row


def audit(root):
    checkpoint = read(root / "boundary.json")
    g = checkpoint["timeline"]
    calls = {read(p)["id"]: p for p in root.glob("calls/OSA/*/response.json")}
    attempts = []
    payloads = []
    systems = []
    for ev in g["events"]:
        if ev["event_type"] != "assessment":
            continue
        response = calls[ev["request"]]
        q = read(response.with_name("request.json"))
        system, user = q["messages"]
        systems.append(system)
        payloads.append(json.loads(user["content"]))
        attempts.append(replay(g["task"], q, read(response), ev))
    first, retry = payloads
    assert systems[0] == systems[1]
    assert retry["correction"]["error"] == attempts[0]["original_error"]
    return dict(
        task=root.name,
        fallback=any(e["event_type"] == "opening_fallback" for e in g["events"]),
        retry_changed_fields=sorted(
            k for k in first.keys() | retry.keys() if first.get(k) != retry.get(k)
        ),
        feedback_fields=sorted(retry["correction"]),
        retry_current=retry["correction"]["current"],
        attempts=attempts,
    )


def main():
    protocol = read(Path("artifacts/local-v353/protocol.json"))
    cases = [audit(Path("runs/local-v353/opening/320") / name) for name in protocol["tasks"][:4]]
    attempts = [a for c in cases for a in c["attempts"]]
    totals = dict(
        openings=len(cases),
        fallbacks=sum(c["fallback"] for c in cases),
        attempts=len(attempts),
        calls=sum(a["calls"] for a in attempts),
        schema_valid=sum(a.get("schema_errors") == [] for a in attempts),
        first_rejection=Counter(a["failure"] for a in attempts),
        tasks_with_valid_contact_filter=sum(
            any(a.get("contact_filter", {}).get("accepted") for a in c["attempts"]) for c in cases
        ),
        **{k: sum(a[k] for a in attempts) for k in ("input", "output", "reasoning")},
    )
    print(
        json.dumps(
            dict(seed=320, offline_only=True, totals=totals, cases=cases),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
