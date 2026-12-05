"""Describe an independent review of an owner's version using native published artifacts."""

from copy import deepcopy
from . import software_organization_design as opening
from .software_organization_experience import identity


def resolve(packet, proposed):
    design = deepcopy(proposed)
    routes = []
    for p in design.get("packages", []):
        check = p.get("verification") or {}
        if (
            p.get("owner") in opening.native.POOL
            and check.get("reviewer") in opening.native.POOL
            and check["reviewer"] != p["owner"]
            and check.get("target") == "owner_candidate"
        ):
            routes.append(
                dict(
                    package=p["id"],
                    producer=p["owner"],
                    reviewer=check["reviewer"],
                    target="owner_candidate",
                    via="published_patch",
                    condition="Owner fixes the intended candidate; reviewer obtains its exact immutable patch and checks that version. Subsequent edits need a new reference.",
                )
            )
            check["target"] = "published_patch"
    plan, ops = opening.compile_design(packet, design)
    return dict(
        intent_sha256=identity(proposed),
        compiled_design=design,
        plan=plan,
        operations=ops,
        routes=routes,
    )


def activate(w, rt, packet, proposal):
    solved = resolve(packet, proposal)
    claim = dict(
        packet, original_intent=solved["intent_sha256"], publication_routes=solved["routes"]
    )
    applied = opening.activate(w, rt, claim, solved["compiled_design"])
    for route in solved["routes"]:
        for m in (route["producer"], route["reviewer"]):
            applied["briefs"][m].setdefault("candidate_publication_routes", []).append(route)
    return dict(**applied, routes=solved["routes"], original_intent=solved["intent_sha256"])
