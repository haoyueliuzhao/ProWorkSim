"""Local decision records and bounded, explicitly frozen organizational advice."""

from copy import deepcopy
from hashlib import sha256
import json


def traces(run, instance, events, terminal, registry, score=None):
    """Windows partition events. Within-window changes imply neither adoption nor benefit."""
    decisions = [e for e in events if e["event_type"] == "partner_decision"]
    for i, d in enumerate(decisions):
        n = d["event_id"]
        first = d.get("source_event")
        end = decisions[i + 1]["event_id"] - 1 if i + 1 < len(decisions) else len(events)
        window = events[n:end]
        result = next(
            (
                e
                for e in window
                if e["event_type"] == "organization_result" and e["source_event"] in (n, first)
            ),
            None,
        )
        pre = events[first - 1] if first else {}
        applied = next(
            (
                e
                for e in window
                if e["event_type"] in ("partner_reassigned", "partner_retired", "input_binding","pool_work")
                and e.get("source_event") == n
            ),
            None,
        )
        state = (
            result["status"]
            if result
            else (
                "activated"
                if applied
                else "kept"
                if d.get("operation") == "KEEP" and d["status"] == "accepted"
                else "unknown"
            )
        )
        reports = [e["finding"] for e in window if e["event_type"] == "send" and e["actor"] != "A" and e["target"]=="A"]
        yield dict(
            id=f"{run}/E{n}",
            instance=instance,
            protocol=pre.get("pre_state", {}).get("protocol", "v363")
            if pre.get("pre_state", {}).get("pool")
            else "v358"
            if "pre_state" in pre
            else "v357"
            if first
            else "historical",
            pre=pre.get("pre_state")
            or {
                k: pre[k]
                for k in ("before", "tree", "kinds", "offered", "remaining", "experience", "digest")
                if k in pre
            },
            sources=d.get("sources", []),
            version=d["organization_version"],
            request=d.get("request"),
            operation=d.get("operation"),
            decision_tokens=d.get("tokens"),
            arguments=d.get("arguments"),
            proposal=d["status"],
            execution=state,
            applied_version=applied["organization_version"] if applied else None,
            resulting_work=applied.get("item", applied.get("assignment")) if applied else None,
            new_artifacts=[
                e["artifact"] for e in window if e["event_type"] == "send" and e.get("artifact")
            ],
            next_observations=[
                e["event_id"]
                for e in window
                if e["event_type"]
                in ("check_result", "artifact_review", "assignment_presented", "partner_resumed")
            ],
            outputs={
                f: {
                    k: registry["receipts"][f].get(k)
                    for k in (
                        "seen",
                        "file_seen",
                        "reported_use",
                        "applied",
                        "integrated",
                        "files_in_export",
                    )
                }
                for f in reports
            },
            terminal=dict(
                delivery=terminal.get("delivery_status"),
                run_tokens=terminal.get("tokens"),
                official_pass=score,
            ),
            contribution=None,
            misleading=None,
            rework=None,
        )


# No repository text, model rationale or scoring payload reaches a later decision.
CONTEXT = {
    "report",
    "review",
    "block",
    "adjustment_request",
    "repeated_block",
    "first_published_source",
    "candidate_changed",
}
ADVICE = {
    "KEEP": "Keep ongoing useful work.",
    "REVIEW": "Consider a distinct check on the current published tree.",
    "WAIT": "Wait only for a specified future product while A continues.",
    "REDIRECT": "Consider an uncovered requirement and name the expected evidence.",
    "END_B": "Retire redundant work if A can proceed.",
}
LIMITS = {
    "stale",
    "no_new_evidence",
    "unconfirmed",
    "late",
    "not_used",
    "cost",
    "no_counterexample_yet",
}


def digest(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def freeze(revisions, sources):
    """Replay append-only edits. External reviewers choose advice, never infer causal scores."""
    active = {}
    versions = {}
    history = set()
    for row in revisions:
        key = row["id"]
        if row["version"] != versions.get(key, 0) + 1:
            raise ValueError("conflicting revision")
        versions[key] = row["version"]
        if row["operation"] == "withdraw":
            if key not in active:
                raise ValueError("unknown withdrawal")
            del active[key]
            continue
        op = row["operation"]
        if op not in {"add", "edit", "merge"} or (op == "add") == (key in active):
            raise ValueError("unknown or duplicate entry")
        ctx, advice, limit = row["context"], row["advice"], row["limit"]
        if ctx not in CONTEXT or advice not in ADVICE or limit not in LIMITS:
            raise ValueError("non-organizational content")
        ids = set(row["sources"])
        if not ids or not ids <= sources.keys():
            raise ValueError("missing provenance")
        history.update(ids)
        ids.update(active.get(key, {}).get("sources", []))
        if op == "merge":
            if (
                not row["merge"]
                or key in row["merge"]
                or not set(row["merge"]) <= active.keys()
                or len(set(row["merge"])) != len(row["merge"])
            ):
                raise ValueError("invalid merge")
            for other in row["merge"]:
                ids.update(active.pop(other)["sources"])
        active[key] = dict(
            version=row["version"],
            context=ctx,
            advice=advice,
            limit=limit,
            sources=sorted(ids),
            outcomes=[
                dict(
                    operation=sources[i]["operation"],
                    execution=sources[i]["execution"],
                    instance=sources[i]["instance"],
                    version=sources[i]["version"],
                    terminal=sources[i]["terminal"],
                )
                for i in sorted(ids)
            ],
            contribution=None,
        )
        if len({(x["context"], x["advice"], x["limit"]) for x in active.values()}) != len(active):
            raise ValueError("merge equivalent records explicitly")
    # Withdrawing an entry cannot turn a development issue into a holdout.
    used = sorted({sources[i]["instance"] for i in history})
    return dict(entries=active, development=used, digest=digest([active, used]))


def verified(library, instance):
    entries = library["entries"]
    if (
        instance in library["development"]
        or digest([entries, library["development"]]) != library["digest"]
        or any(
            x["advice"] not in ADVICE
            or x["context"] not in CONTEXT
            or x["limit"] not in LIMITS
            or not x["outcomes"]
            or any(r["instance"] == instance for r in x["outcomes"])
            for x in entries.values()
        )
    ):
        raise ValueError("library drift or development task overlap")
    return deepcopy(library)


def retrieve(library, kinds):
    selected = []
    for _, x in sorted(library["entries"].items()):
        if x["context"] in kinds and x["context"] in CONTEXT and x["limit"] in LIMITS:
            selected.append(
                dict(
                    ref=digest(x),
                    context=x["context"],
                    consider=ADVICE[x["advice"]],
                    caution=x["limit"],
                )
            )
            if len(selected) == 2:
                break
    return selected


if __name__ == "__main__":
    from argparse import ArgumentParser
    from pathlib import Path

    parser = ArgumentParser(
        description="Freeze reviewed organization-only revisions against decision records."
    )
    parser.add_argument("revisions", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("decisions", nargs="+", type=Path)
    args = parser.parse_args()
    sources = {}
    for file in args.decisions:
        for line in file.read_text().splitlines():
            row = json.loads(line)
            if sources.setdefault(row["id"], row) != row:
                raise ValueError("ambiguous decision ID")
    frozen = freeze(map(json.loads, args.revisions.read_text().splitlines()), sources)
    with args.output.open("x") as out:
        json.dump(frozen, out, indent=2)
