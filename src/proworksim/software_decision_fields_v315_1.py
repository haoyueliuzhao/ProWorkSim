"""Offline candidate for future runs. Never infer an action from malformed JSON."""

from types import SimpleNamespace

from . import software_organization_context_v313 as context
from .software_fixed_organization_clone_v131 import clone_function

shared = context.previous.shared
prior = context.previous.prior
PROMPT = (
    context.previous.UPDATE.replace("Your explanation is\nfor offline audit only.", "")
    + """
Return exactly three JSON string fields in the tool call: choice, gap, review.
Copy one offered value for each field. These are the entire decision. Do not include
free text, explanations, nested objects or extra keys. The controller logs the public
evidence, options, selected gap and reassessment condition separately."""
)


def query(ask, phase, system, data, spec, trace):
    if phase != "organization":
        raise ValueError("Mid-task organization only")
    schema = shared.obj({name: spec["properties"][name] for name in ("choice", "gap", "review")})
    return shared.query(ask, phase, system, data, schema, trace)


class Strategy(context.Strategy):
    _assess = clone_function(
        prior.Strategy.assess,
        {
            **vars(prior),
            "shared": SimpleNamespace(**{**vars(shared), "query": query}),
            "legal_menu": context.menu,
            "UPDATE": PROMPT,
        },
    )
