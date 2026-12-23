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


GAP_GUIDE = """Use unresolved_work to compare the issue with actual edits, B's reported limits and versioned results. A tool name, a file view, a plan or a thought proves no validation. Missing receipts mean unknown, not failure. A filed report is a claim; only its cited check supports that target. KEEP if B is already closing the gap. If the old question is exhausted but a different answer could change A's repair, REASSIGN a specific requirement and a different deliverable (for example, an entry path, boundary, or comparison of the available candidate). Do not end B just because A read a report. END_B when the remaining contribution would be redundant or too late. No quota for changes."""


def work_gap(t):
    """Read through the current event only. Do not infer satisfaction of an issue from a suite."""
    now, base = t.current["A"], t.task["base_tree"]
    latest = {}
    for e in t.events:
        review = e["event_type"] == "artifact_review" and e["actor"] == "B"
        if not review and not (e["event_type"] == "check_result" and e["actor"] == "A"):
            continue
        r = e["result"] if review else e
        tree = r.get("tree") or e["project_version"]
        target = r.get("test_target") or r.get("target") or r.get("invocation")
        ref = r.get("reference") or {}
        valid = r.get("status") in ("passed", "failed") and (r.get("tests") or 0) > 0
        matched = (
            valid
            and tree != base
            and r.get("method") == "compare"
            and target
            and ref.get("tree") == base
            and ref.get("status") in ("passed", "failed")
            and (ref.get("tests") or 0) > 0
        )
        latest[e["actor"], tree, target, valid, r.get("method")] = dict(
            event=e["event_id"],
            by=e["actor"],
            tree=tree,
            current=tree == now,
            target=target,
            outcome=r["status"],
            tests=r.get("tests"),
            usable=valid,
            baseline=ref.get("status") if matched else None,
            different_status=ref["status"] != r["status"] if matched else None,
        )
    receipts = sorted(latest.values(), key=lambda x: x["event"])
    current = [r for r in receipts if r["current"] and r["usable"]]
    reports = [
        dict(
            id=fid,
            tree=m["tree"],
            presented=bool(m["seen"]),
            claim=m.get("verbatim", m["claim"])[:480],
        )
        for fid, m in t.messages.items()
        if m["author"] == "B"
        and m["recipient"] == "A"
        and t.events[m["sent"] - 1].get("mode") in ("explicit", "automatic_finish")
    ]
    gaps = []
    if now == base:
        gaps.append("No owner change yet. A reproduction on base cannot verify a repair.")
    elif not current:
        gaps.append(
            "No counted result on this exact owner version. Check which reported behavior still needs evidence."
        )
    else:
        if any(r["outcome"] == "failed" for r in current):
            gaps.append(
                "Current failing target needs explanation. Check whether it also failed on base."
            )
        if not any(r["different_status"] for r in current):
            gaps.append(
                "No observed pass/fail distinction on a matched target. Which issue example would distinguish the versions?"
            )
    if now != base and not any(r["by"] == "B" for r in current):
        gaps.append(
            "No counted peer check of the current tree. Assess B's separate evidence before requesting one."
        )
    return dict(
        owner_changed_paths=sorted(t.registry["current_files"].get("A", {}))[:8],
        latest_partner_report=reports[-1] if reports else None,
        latest_receipts=receipts[-3:],
        current_failed_targets=[r["target"] for r in current if r["outcome"] == "failed"][:3],
        open_questions=gaps or ["Issue coverage beyond the checked targets remains unknown."],
    )
