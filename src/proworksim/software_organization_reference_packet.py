"""Two-step blinded reference packets for offline organization experiments."""

from .software_organization_experience import identity

RATERS = ("codex", "deepseek")
NEED_VOTES = {"observed", "no_observed_need", "unknown"}
FIT_VOTES = {"applicable", "inapplicable", "unknown"}


def need_packet(state):
    project = state["project_graph"]
    # All paths originate in the decision-time public state. Keep whole public issue and concrete receipts.
    fields = (
        "coverage",
        "incident",
        "trigger",
        "channel_requests",
        "triggering_channel_message",
        "structural_facts",
        "work_product_states",
        "candidate_validation",
        "recent_public_test_receipts",
        "peer_findings",
        "owner_next_steps",
        "same_selection_checks",
    )
    evidence = {k: project[k] for k in fields if k in project}
    evidence.update(
        organization=state["organization_graph"],
        obligations=state["obligation_graph"],
        resources=state["resources"],
        permissions=state.get("execution_access"),
    )
    refs = {k: identity(v) for k, v in evidence.items() if v is not None}
    site = identity(["need-reference-v291", refs])
    return dict(site=site, stage="need", evidence=evidence, source_refs=refs)


def seal_need(packet, rater, ballot):
    if (
        rater not in RATERS
        or ballot.get("site") != packet["site"]
        or ballot.get("verdict") not in NEED_VOTES
    ):
        raise ValueError("Wrong rater, need verdict or snapshot")
    claims = ballot.get("needs")
    if not isinstance(claims, list) or bool(claims) != (ballot["verdict"] == "observed"):
        raise ValueError(
            "An observed need requires a grounded claim; normal and unknown stay distinct"
        )
    seen = set()
    for item in claims:
        if (
            not item.get("id")
            or item["id"] in seen
            or item.get("obligation") not in packet["evidence"]["obligations"]
            or not item.get("source_refs")
            or any(r not in packet["source_refs"].values() for r in item["source_refs"])
            or not item.get("obstacle")
            or not item.get("normal_alternative")
        ):
            raise ValueError("Unbound need or missing alternative")
        seen.add(item["id"])
    if not ballot.get("reason"):
        raise ValueError("Missing reason")
    return dict(
        site=packet["site"],
        rater=rater,
        ballot=ballot,
        lock=identity([packet["site"], rater, ballot]),
    )


def choice_packet(state, locked, rater):
    packet = need_packet(state)
    if rater not in RATERS or set(locked) != set(RATERS):
        raise ValueError("Both sealed need judgments are required before revealing options")
    for name in RATERS:
        rec = locked[name]
        if seal_need(packet, name, rec["ballot"]) != rec:
            raise ValueError("Need judgment changed or snapshot mismatched")
    options = {
        k: {
            f: c[f]
            for f in (
                "operations",
                "base_version",
                "target_version",
                "producer",
                "consumer",
                "artifact",
                "reserved_worker_actions",
            )
            if f in c
        }
        for k, c in state["candidates"].items()
    }
    options["KEEP"] = dict(operations=[], base_version=state["organization_graph"]["version"])
    return dict(
        **{k: v for k, v in packet.items() if k != "stage"},
        stage="applicability",
        own_frozen_need=locked[rater]["ballot"],
        reference_locks={k: v["lock"] for k, v in locked.items()},
        options=options,
    )


def validate_choice(packet, choice):
    if (
        choice.get("site") != packet["site"]
        or choice.get("option") not in packet["options"]
        or choice.get("verdict") not in FIT_VOTES
    ):
        raise ValueError("Invalid applicability judgment")
    refs = choice.get("source_refs", [])
    if not choice.get("reason") or any(v not in packet["source_refs"].values() for v in refs):
        raise ValueError("Unbound applicability evidence")
    if choice["verdict"] == "applicable" and (not choice.get("first_action") or not refs):
        raise ValueError("Applicable requires a feasible first action and public evidence")
    if choice["verdict"] == "unknown" and not choice.get("missing_evidence"):
        raise ValueError("Unknown must identify missing evidence")
    return identity([packet["site"], packet["reference_locks"], choice])
