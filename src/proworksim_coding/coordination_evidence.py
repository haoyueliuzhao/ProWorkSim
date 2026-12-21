"""Small per-recipient deltas; never send another member's private conversation."""

from .artifacts import classify
from .reliability import relevant_files


def candidate(t, member):
    files = t.registry["current_files"].get(member, {})
    current = relevant_files({"files": files})
    key = t.registry["latest"].get(member)
    source = [p for p in current if classify(p) == "source"]
    additions = set(t.registry.get("additions", {}).get(member, []))
    prior = any(
        x["author"] == member and x["kinds"].get("source") for x in t.registry["items"].values()
    )
    checks = [
        r
        for r in t.checks.get(member, [])
        if r.get("tree") == t.current[member]
        and r.get("tests")
        and r["status"] in ("passed", "failed")
    ]
    return dict(
        tree=t.current[member],
        artifact=key,
        changed=len(files),
        possible_source=source[:5],
        modified_existing_source=[p for p in source if p not in additions][:5],
        new_source_like_files=sum(p in additions for p in source),
        no_source_now_after_prior_edits=bool(prior and not source),
        current_checks=[r["event"] for r in checks[-4:]],
        note="File classification is heuristic. Confirm the exported change, its user-visible behavior and regressions. Passing a selected test is only evidence for that check.",
    )


def feed(t, viewer):
    """Only published deliveries addressed to this member; advance on a rendered request."""
    start = getattr(t, "feed_cursor", {}).get(viewer, 0)
    rows = []
    for fid, m in t.messages.items():
        if m["recipient"] != viewer or m["sent"] <= start:
            continue
        product = t.registry["items"][m["artifact"]]
        rows.append(
            dict(
                event=m["sent"],
                author=m["author"],
                recipient=viewer,
                finding=fid,
                artifact=product["id"],
                base=product["base"],
                version=product["tree"],
                files=list(product["files"])[:4],
                kind="patch" if m["patch"] else "report",
            )
        )
    return sorted(rows, key=lambda r: r["event"])[:6]


def acknowledge(t, viewer, rows, request):
    if not rows or not request:
        return
    if not hasattr(t, "feed_cursor"):
        t.feed_cursor = {}
    t.feed_cursor[viewer] = rows[-1]["event"]
    t.emit("activity_presented", viewer, request=request, sources=[r["event"] for r in rows])


def classify_failure(exc):
    if isinstance(exc, TimeoutError):
        return "timeout_outcome_unknown"
    if isinstance(exc, ConnectionError):
        return "transport_outcome_unknown"
    return "execution_interrupted"
