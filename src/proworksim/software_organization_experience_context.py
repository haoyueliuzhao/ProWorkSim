"""Build a retrieval-only view of published events from multiple native graph versions."""

from copy import deepcopy
from . import software_conditional_experience as memory


def mapping(value):
    return value if isinstance(value, dict) else {}


def response_context(state):
    graph = state["project_graph"]
    existing = mapping(graph.get("trigger"))
    if existing.get("type") and existing["type"] != "unknown":
        return state, dict(kind=existing["type"], source="project_graph.trigger")
    incident = mapping(graph.get("incident"))
    test = mapping(graph.get("test"))
    receipts = incident.get("receipts") or []
    versions = incident.get("tested_versions") or []
    coverage = mapping(graph.get("coverage"))
    activity = mapping(coverage.get("activity"))
    kind = None
    if (
        incident.get("target_kind") == "test"
        and incident.get("target")
        and incident.get("id")
        and incident.get("package")
        and incident["package"] == test.get("package")
        and test.get("passed") is False
        and isinstance(receipts, list)
        and len(receipts) >= 2
        and all(isinstance(c, str) and c for c in receipts)
        and len(set(receipts)) == len(receipts)
        and isinstance(versions, list)
        and len(versions) == len(receipts)
        and all(
            isinstance(v, dict) and v.get("object_id") and v.get("version_id") for v in versions
        )
        and test.get("command") in receipts
        and test.get("reference") == versions[receipts.index(test["command"])]
    ):
        kind = "failure"
        basis = dict(
            source="project_graph.incident + project_graph.test",
            incident=incident["id"],
            target=incident["target"],
            receipts=receipts,
            tested_versions=versions,
        )
    elif isinstance(coverage.get("reason"), str) and coverage["reason"].startswith(
        "prespecified opportunity "
    ):
        kind = "scheduled_observation"
        basis = dict(source="coverage.reason", step=activity.get("step"))
    elif coverage.get("reason") == "action_rejected" and any(
        isinstance(mapping(v).get("rejected"), int) and v["rejected"] > 0
        for v in mapping(activity.get("members")).values()
    ):
        kind = "refusal_signal"
        basis = dict(
            source="coverage.reason + member rejection count",
            step=activity.get("step"),
            granularity="aggregate; specific native rejection unavailable",
        )
    elif (
        coverage.get("reason") == "activity_gap"
        and isinstance(activity.get("opportunities_since_distinct_activity"), int)
        and activity["opportunities_since_distinct_activity"] > 0
    ):
        kind = "activity_signal"
        basis = dict(
            source="coverage.reason + observable action interval",
            step=activity.get("step"),
            granularity="progress proxy; organizational stall unconfirmed",
        )
    if kind is None:
        return state, dict(kind="unknown", source=None)
    result = deepcopy(state)
    result["project_graph"]["trigger"] = {**existing, "type": kind, "reason": basis["source"]}
    return result, dict(kind=kind, **basis)


def retrieve_response(records, state):
    view, source = response_context(state)
    return dict(cards=memory.retrieve(records, "response", view), evidence=source)
