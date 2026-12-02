"""Bind the planner's public identifiers to runtime objects without allocating work for it."""

from copy import deepcopy
from . import software_initial_organization_v266 as base


def bind(packet, proposed):
    base.Draft202012Validator(base.schema(packet)).validate(proposed)
    plan = deepcopy(proposed)
    packages = plan["packages"]
    aliases = {p["id"]: p["id"] for p in packages}
    if len(packages) == 1:
        aliases[packages[0]["id"]] = base.ROOT_WORK
    local = []
    implied = []
    edges = []
    for p in packages:
        p["id"] = aliases[p["id"]]
        owner = p["owner"]
        if not p["collaborate"] and (
            owner != base.A
            or p["support_role"] != "none"
            or p["reviewer"] != "none"
            or p["integrator"] not in ("none", owner)
        ):
            p["collaborate"] = True
            implied.append(p["id"])
    for edge in plan["relations"]:
        if edge["upstream"] not in aliases or edge["downstream"] not in aliases:
            raise ValueError("Unknown package reference")
        e = {
            **edge,
            "upstream": aliases[edge["upstream"]],
            "downstream": aliases[edge["downstream"]],
        }
        if e["upstream"] == e["downstream"] and e["kind"] != "must_wait":
            local.append(dict(package=e["upstream"], kind=e["kind"], evidence=e["evidence"]))
        else:
            edges.append(e)
    plan["relations"] = edges
    ops = base.compile_graph(packet, plan)
    return dict(
        graph=plan,
        aliases=aliases,
        within_package_evidence=local,
        required_channels=implied,
        operations=ops,
    )
