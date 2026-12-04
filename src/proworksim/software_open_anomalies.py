"""Observable event predicates and open sequence hypotheses, independent of OSA policy or scoring."""

from collections import defaultdict
from itertools import combinations


def symbol(e):
    outcome = e.get("test_status", e["status"])
    return e["tool"] + "/" + str(outcome)


def subject(e):
    if e.get("selection"):
        return ("test", str(sorted(e["selection"].items())))
    for k in ("patch_id", "report_id", "path", "task_id"):
        if e.get(k):
            return k, e[k]
    return None


def seeds(events, *, include_readiness_observations=True):
    out = []
    failed = defaultdict(list)
    delivery = defaultdict(list)
    for e in events:
        key = (e["actor"], subject(e), (e.get("version") or "").partition("/")[0])
        if e.get("executed") and subject(e) and e.get("version"):
            if e.get("test_passed"):
                failed[key] = []
            elif e.get("test_status") in ("failed", "error", "verified_failure"):
                failed[key].append(e["id"])
                if len(failed[key]) >= 2:
                    out.append(("A1", failed[key][-2:]))
        if include_readiness_observations and e.get("not_ready") and any("upstream" in str(v) for v in e.get("gaps", [])):
            out.append(("A2", [e["id"]]))
        code = (e.get("error") or "").lower()
        if e["status"] == "refused" and any(
            x in code for x in ("merge_conflict", "integration_conflict")
        ):
            out.append(("A3", [e["id"]]))
        if e["status"] == "refused" and any(
            x in code
            for x in (
                "missing_current_test",
                "missing_verification",
                "version_test_required",
                "exact_test_required",
            )
        ):
            out.append(("A4", [e["id"]]))
        if e["tool"] == "submit_integration":
            if e["status"] == "refused":
                delivery[e["actor"]].append(e["id"])
                if len(delivery[e["actor"]]) >= 2:
                    out.append(("A5", delivery[e["actor"]][-2:]))
            elif e["status"] == "ok":
                delivery[e["actor"]] = []
    return out


def actionable_seeds(events):
    """Readiness alone is logged. The scoped observer checks corroboration and recovery."""
    return seeds(events, include_readiness_observations=False)


def matches(pattern, events):
    lin = pattern["sequence"]
    result = []
    for indices in combinations(range(len(events)), len(lin)):
        if any(b - a - 1 > pattern["gap"] for a, b in zip(indices, indices[1:])):
            continue
        selected = [events[i] for i in indices]
        if [symbol(e) for e in selected] != lin:
            continue
        actors = {e["actor"] for e in selected}
        relation = pattern["relation"]
        if (
            relation == "same_actor"
            and len(actors) != 1
            or relation == "different_actors"
            and len(actors) < 2
        ):
            continue
        if relation == "same_subject" and (
            None in [subject(e) for e in selected] or len({subject(e) for e in selected}) != 1
        ):
            continue
        if relation == "same_version" and (
            not all(e.get("version") for e in selected)
            or len({e["version"] for e in selected}) != 1
        ):
            continue
        if pattern.get("unless") == "same_subject_later_succeeds":
            s = subject(selected[-1])
            if s and any(
                subject(e) == s
                and e["status"] == "ok"
                and (not e.get("executed") or e.get("test_passed") is True)
                for e in events[indices[-1] + 1 :]
            ):
                continue
        result.append([e["id"] for e in selected])
    return result


def compile_pattern(proposal, packets):
    wid = proposal["window"]
    if wid not in packets:
        raise ValueError("Unknown discovery window")
    ev = packets[wid]["events"]
    by = {e["id"]: i for i, e in enumerate(ev)}
    ids = proposal["event_ids"]
    if (
        not 2 <= len(ids) <= 4
        or any(k not in by for k in ids)
        or [by[k] for k in ids] != sorted({by[k] for k in ids})
    ):
        raise ValueError("Witness sequence is not a chronological set")
    steps = [by[k] for k in ids]
    p = dict(
        sequence=[symbol(ev[i]) for i in steps],
        gap=max(b - a - 1 for a, b in zip(steps, steps[1:])),
        relation=proposal["relation"],
        unless=proposal["unless"],
    )
    if ids not in matches(p, ev):
        raise ValueError("Source violates the proposed relation or exclusion")
    return p
