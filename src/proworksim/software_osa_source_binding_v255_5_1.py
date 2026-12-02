"""Resolve an unchanged public menu by identity, including the labels shown by that menu."""

from copy import deepcopy
import re

from jsonschema import Draft202012Validator

from . import software_osa_reference_v255_5 as sections

wire = sections.wire
public_state = sections.public_state
Observer = sections.Observer
snapshot = sections.snapshot
old = sections.old


def displayed_sources(state):
    # Match only representations actually constructed by the frozen menu.
    forms = {}
    for key, excerpt in sections.passages(state).items():
        packages = [
            tid
            for tid, work in state["obligation_graph"].items()
            if any(
                excerpt in (c.get("public_quote") or "").replace("\r\n", "\n")
                for c in work.get("behavior_checks", [])
            )
        ]
        if packages:
            label = f"{key} [{', '.join(packages)}]"
            preview = " ".join(excerpt.split())[:96]
            for form in (key, label, f"{label} ({preview})"):
                forms[form] = excerpt
    return forms


def translate(state, args):
    Draft202012Validator(wire(state)["tools"][0]["function"]["parameters"]).validate(args)
    forms = displayed_sources(state)
    translated = deepcopy(args)
    for check in translated["work_plan"]["checks"]:
        reference = check["reference"].strip()
        if reference in forms:
            check.update(basis="issue", reference=forms[reference])
        elif reference.casefold().startswith("@expected") or re.search(
            r"@expected\s*:", reference, re.I
        ):
            raise ValueError("Reference does not uniquely match a displayed public source")
        else:
            # Merely mentioning the name of the feature is not a citation.
            check["basis"] = "derive"
    return translated


def intent(state, args):
    return sections.paired.intent(state, translate(state, args))


def apply(world, runtime, state, args):
    return sections.paired.apply(world, runtime, state, translate(state, args))
