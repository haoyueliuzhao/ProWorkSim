"""Opening-only BUILD contract. Raw model replies stay intact in Local's call archive."""

from copy import deepcopy
from graphlib import CycleError, TopologicalSorter
import json

from jsonschema import Draft7Validator

from .model import Local


INSTRUCTIONS = (
    " First choose a roster. Eligible IDs are options, only IDs listed in team are members."
    " Use an array of objects for team and put integrator outside it, in the same BUILD object."
    " The integrator and optional next must be on the roster. Use only listed R IDs in scope."
    " Each needs.producer must be a different roster member. Avoid mutual needs even when soft."
    " A contact grants one outgoing route. Use only other roster members, never self."
    " By default other workers can send to the integrator, but replies require a reverse route."
    " For two-way exchange between A and B, include B in A's contacts and A in B's contacts."
    " Give people with the same scope different angles. Return one concise BUILD."
)


def describe(fn):
    props = fn["parameters"]["properties"]
    fields = props["team"]["items"]["properties"]
    props["integrator"]["description"] = "One member ID from this team. Required at top level."
    props["team"]["description"] = "Array of active members, one object per distinct ID."
    fields["contacts"]["description"] = (
        "Outbound links to other team IDs. Include a return route where feedback is needed."
    )
    fields["scope"]["description"] = "Listed public requirement IDs only. Omit for all."
    fields["needs"]["description"] = "Optional inputs from other team members. No cycles."
    fields["deliver_to"]["description"] = "Omit for integrator. Otherwise name another team member."


def parse(reply):
    try:
        (choice,) = reply["choices"]
        if choice.get("finish_reason") == "length":
            return None
        (call,) = choice["message"]["tool_calls"]
        fn = call["function"]
        if fn["name"] == "BUILD":
            data = json.loads(fn["arguments"])
            if isinstance(data, dict):
                return data
    except (KeyError, ValueError, TypeError, AttributeError):
        pass
    return None


def filter_contacts(reply, spec):
    """Never alter obligations or infer a member. The original compiler validates the result."""
    data = parse(reply)
    if data is None or not Draft7Validator(spec).is_valid(data):
        return reply, []
    members = {p["member"] for p in data["team"]}
    if len(members) != len(data["team"]):
        return reply, []
    removed = []
    for row in data["team"]:
        if "contacts" not in row:
            continue
        owner = row["member"]
        allowed = members - {owner}
        removed.extend([owner, dst] for dst in row["contacts"] if dst not in allowed)
        row["contacts"] = [dst for dst in row["contacts"] if dst in allowed]
    if not removed:
        return reply, []
    trial = deepcopy(reply)
    trial["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"] = json.dumps(data)
    return trial, removed


def feedback(data, spec, rejection):
    """Describe the proposal, not the empty pre-opening team. Never include private reasoning."""
    result = dict(
        instruction="Correct the listed errors. Preserve unaffected choices. Return one complete BUILD."
    )
    if data is None:
        return dict(
            instruction=(
                "No complete draft. Return a concise BUILD. Every row requires member, role and angle."
                " integrator is a top-level ID, never a role. The integration role is integrate."
                " Example of syntax only. Choose your own roster and responsibilities."
            ),
            errors=[rejection],
            syntax_example={
                "team": [
                    {"member": "A", "role": "implement", "angle": "behavior", "contacts": ["B"]},
                    {"member": "B", "role": "verify", "angle": "regression", "contacts": ["A"]},
                ],
                "integrator": "A",
            },
        )
    errors = []
    for error in Draft7Validator(spec).iter_errors(data):
        field = ".".join(map(str, error.path)) or "BUILD"
        if error.validator == "type":
            msg = f"expected {error.validator_value}, received {type(error.instance).__name__}"
        else:
            msg = error.message[:160]
        errors.append(f"{field}: {msg}")
    team = data.get("team")
    if not isinstance(team, list):
        result["shape"] = {
            "team": [{"member": "<ID>", "role": "<role>", "angle": "<angle>"}],
            "integrator": "<ID>",
        }
    elif len(json.dumps(data)) <= 6000:
        result["previous_build"] = data
    if (
        isinstance(team, list)
        and len(team) <= 4
        and all(isinstance(r, dict) and isinstance(r.get("member"), str) for r in team)
    ):
        members = {p["member"] for p in team}
        result["roster"] = sorted(members)
        if len(members) != len(team):
            errors.append("team: repeat no member ID")
        for k in ("integrator", "next"):
            if k in data and data[k] not in list(members) + (["none"] if k == "next" else []):
                errors.append(f"{k}: choose from roster")
        upstream = {}
        available = set(spec["properties"]["team"]["items"]["properties"]["scope"]["items"]["enum"])
        covered = set()
        for i, row in enumerate(team):
            m = row["member"]
            peers = members - {m}
            prefix = f"team.{i}"
            scope = row.get("scope") or available
            if isinstance(scope, (list, set)):
                covered.update(v for v in scope if isinstance(v, str))
            if row.get("deliver_to", "none") not in ["none", *peers] and not (
                m == row.get("deliver_to") == data.get("integrator")
            ):
                errors.append(f"{prefix}.deliver_to: omit or use {sorted(peers)}")
            upstream[m] = set()
            needs = row.get("needs", [])
            for j, e in enumerate(needs if isinstance(needs, list) else []):
                producer = e.get("producer") if isinstance(e, dict) else None
                if not isinstance(producer, str) or producer not in peers:
                    errors.append(
                        f"{prefix}.needs.{j}.producer: choose another member from {sorted(peers)} or omit this need"
                    )
                else:
                    upstream[m].add(producer)
            contacts = row.get("contacts", [])
            if isinstance(contacts, list) and any(x not in sorted(peers) for x in contacts):
                errors.append(f"{prefix}.contacts: omit or select from {sorted(peers)}")
        if available - covered:
            errors.append(f"scope: cover {sorted(available - covered)}")
        if not any(p.get("role") == "implement" for p in team):
            errors.append("team: include an implementer")
        try:
            list(TopologicalSorter(upstream).static_order())
        except CycleError as exc:
            errors.append(f"needs: break cycle {exc.args[1]}")
    result["errors"] = errors[:16] or [rejection]
    return result


class OpeningModel(Local):
    """Restrict this adapter to the initial BUILD calls; workers use the normal Local client."""

    previous = None

    def __call__(self, member, wire):
        wire = deepcopy(wire)
        (tool,) = wire["tools"]
        fn = tool["function"]
        if member != "OSA" or fn["name"] != "BUILD":
            raise ValueError("opening only")
        describe(fn)
        system, user = wire["messages"]
        system["content"] += INSTRUCTIONS
        state = json.loads(user["content"])
        spec = fn["parameters"]
        if "correction" in state:
            state["correction"] = feedback(self.previous, spec, state["correction"]["error"])
            user["content"] = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
        raw = super().__call__(member, wire)
        if raw.get("stop"):
            return raw
        self.previous = parse(raw)
        answer, removed = filter_contacts(raw, spec)
        with (self.folder / "opening-review.jsonl").open("a") as stream:
            print(
                json.dumps(
                    dict(request=raw["id"], removed_contacts=removed, retry="correction" in state)
                ),
                file=stream,
            )
        return answer
