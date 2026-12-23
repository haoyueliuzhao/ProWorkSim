"""Expose only effects observable at a completed owner turn. No correctness oracle."""

from .artifacts import classify
from .reliability import relevant_files

GUIDE = """Read owner_response as the first observed action on the request containing the material. It does not prove use or agreement. Distinguish diagnosis from a checked repair. Identical pass results on the original and candidate do not establish coverage. A draft or a reproduction script need not contain a repair. Check for a still-uncovered behavior, entry path or regression before retiring B. Reassign only if a distinct useful check remains; retain or end B when appropriate. A may finish without waiting."""


def source_paths(t):
    files = t.registry["current_files"].get("A", {})
    added = set(t.registry.get("additions", {}).get("A", []))
    # New standalone scripts and test fixtures do not constitute the first repair.
    return sorted(
        p for p in relevant_files({"files": files}) if classify(p) == "source" and p not in added
    )


def reactions(events):
    """A review can be logged after that turn's action. Join by physical request ID."""
    actions = {
        rid: e
        for e in events
        if e["event_type"] == "action" and e["actor"] == "A"
        for rid in e.get("requests", [])
        if rid
    }
    result = {}
    for e in events:
        if e["actor"] != "A" or e["event_type"] not in ("presented", "review_presented"):
            continue
        a = actions.get(e.get("request"))
        if a is None or not a["tools"]:
            continue
        result.setdefault(
            e["source_event"],
            dict(
                presentation=e["event_id"],
                action=a["event_id"],
                tools=a["tools"],
                tree=a["project_version"],
                exit_codes=a.get("exit_codes", []),
            ),
        )
    return result


def candidate(t):
    paths = source_paths(t)
    if not paths:
        return None
    for fid, msg in reversed(t.messages.items()):
        if (
            msg["author"] == "A"
            and msg["recipient"] == "B"
            and msg["patch"]
            and msg["tree"] == t.current["A"]
        ):
            return fid
    return None


def eligible(t, signals):
    responses = reactions(t.events)
    for event, key in signals:
        if key[0] in ("report", "review"):
            answer = responses.get(event["event_id"])
            if not answer:
                continue
            event = dict(event, owner_response=answer)
        yield event, key
    fid = candidate(t)
    if fid:
        row = t.events[t.messages[fid]["sent"] - 1]
        yield dict(row, candidate_id=fid), ("first_published_source",)


def comparison(result):
    base = result.get("reference") or {}

    def valid(r):
        return r.get("status") in ("passed", "failed") and bool(r.get("tests"))

    return dict(
        baseline=base.get("status"),
        baseline_tests=base.get("tests"),
        version_outcomes_differ=(base["status"] != result["status"])
        if valid(base) and valid(result)
        else None,
    )
