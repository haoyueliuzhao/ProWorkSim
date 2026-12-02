"""Build a runtime opening from a public packet using the canonical object binder on the first reply."""

import json
from jsonschema import ValidationError

from .software_initial_organization_v266 import PROMPT, schema
from .software_opening_bindings_v266 import bind
from .software_osa_decision_v263 import request


def submit(packet, body):
    calls = body["choices"][0]["message"].get("tool_calls") or []
    if len(calls) != 1 or calls[0]["function"]["name"] != "submit_initial_graph":
        raise ValueError("Submit exactly one initial organization")
    return bind(packet, json.loads(calls[0]["function"]["arguments"]))


def build(packet, ask):
    """The caller supplies a metered dispatcher. Only an invalid submission consumes the optional repair."""
    spec = schema(packet)
    material = packet
    receipts = []
    for phase in ("draft", "repair"):
        wire = request(PROMPT, material, spec, "submit_initial_graph")
        wire["max_tokens"] = 4096
        result = ask(wire, phase)
        receipts.append(dict(phase=phase, tokens=result["usage"]["total_tokens"]))
        try:
            return dict(status="compiled", opening=submit(packet, result), requests=receipts)
        except (ValueError, ValidationError) as exc:
            problem = str(exc).splitlines()[0][:900]
            if phase == "repair":
                return dict(status="graph_rejected", reason=problem, requests=receipts)
            material = dict(
                original=packet,
                previous=result["choices"][0]["message"],
                error=problem,
                instruction="Return the complete corrected graph. Verification can refer to an obligation owned by another member; represent that work through a scoped support or reviewer duty. Each obligation has exactly one responsible package.",
            )
