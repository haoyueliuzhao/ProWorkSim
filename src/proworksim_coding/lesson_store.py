"""Offline experience store. Never import future outcomes or episode text into the OSA policy."""

from .experience import digest

TRIGGERS = {
    "applied_unverified",
    "repeated_check",
    "unreturned",
    "regression",
    "blocked",
    "new_candidate",
}
FIELDS = ("trigger", "action", "expected", "unless")
REPAIRS = {
    "unsupported": "Cite precise observations and check the snapshot, actor and actual outcome.",
    "vague": "Specify a possible organizational action and an observable next outcome.",
    "duplicate": "Check existing rules before adding a new entry. Merge only equivalent claims.",
    "boundary": "State one exception and a stopping condition.",
    "obsolete": "Check compatibility with the current protocol and record a supersession.",
    "retrieval": "Audit trigger matching separately. Do not rewrite the generator.",
    "application": "Audit adoption and execution separately. Do not rewrite the generator.",
    "harmful": "Suspend this advice and inspect its counterexample before reuse.",
}


def candidate(packet, card):
    if not isinstance(card, dict) or set(card) != set(FIELDS) | {"events", "observation"}:
        return False
    ids = card["events"]
    if not isinstance(ids, list) or not 2 <= len(ids) <= 4 or not all(type(v) is int for v in ids):
        return False
    if len(set(ids)) != len(ids) or not set(ids) <= {e["event_id"] for e in packet["events"]}:
        return False
    return (
        all(
            isinstance(card[k], str) and 0 < len(card[k].strip()) <= 240
            for k in (*FIELDS, "observation")
        )
        and card["trigger"] in TRIGGERS
    )


def freeze(batch, author, strategy, sources, revisions):
    """Reviews bind to exact proposals. Do not infer factual correctness from an event ID."""
    entries = {}
    seen = set()
    for rev in revisions:
        op, key = rev["op"], rev["id"]
        if op == "withdraw":
            entries.pop(key)
            continue
        if (
            op not in ("add", "edit", "merge")
            or (op == "add" and key in seen)
            or (op != "add" and key not in entries)
        ):
            raise ValueError("conflicting delta")
        i = rev["packet"]
        rec = sources[i]
        card = rec["card"]
        if not candidate(rec["packet"], card) or digest([rec["packet"], card]) != rev["binding"]:
            raise ValueError("unverified source")
        if (
            rev["factual"] is not True
            or not rev.get("rationale")
            or not all(
                type(rev[k]) is int and rev[k] in (0, 1, 2)
                for k in ("actionable", "scope", "novel")
            )
        ):
            raise ValueError("unreviewed or unsupported")
        if min(rev["actionable"], rev["scope"]) == 0 or (op == "add" and not rev["novel"]):
            raise ValueError("insufficient scope, action or novelty")
        content = {k: card[k] for k in FIELDS}
        prior = entries.get(key, {})
        if op == "merge" and prior["content"] != content:
            raise ValueError("review changed content as edit")
        if any(v["content"] == content and k != key for k, v in entries.items()):
            raise ValueError("duplicate")
        seen.add(key)
        entries[key] = dict(
            content=content,
            sources=prior.get("sources", [])
            + [dict(packet=i, events=card["events"], binding=rev["binding"])],
        )
    book = dict(
        batch=batch, author=author, strategy=strategy, entries=entries, revision=digest(revisions)
    )
    return dict(book, digest=digest(book))


def project(book, source):
    payload = {k: v for k, v in book.items() if k != "digest"}
    if book["digest"] != digest(payload) or book["batch"] != source:
        raise ValueError("future or changed library")
    return [dict(id=k, **v["content"]) for k, v in sorted(book["entries"].items())]


def feedback(book, records):
    from collections import Counter

    counts = {k: Counter() for k in book["entries"]}
    seen = set()
    for row in records:
        k = row["id"]
        if row["book"] != book["digest"] or (k, row["run"]) in seen:
            raise ValueError("incorrect feedback binding")
        seen.add((k, row["run"]))
        if row["stage"] not in ("retrieval", "presentation", "adoption", "execution"):
            raise ValueError("unknown stage")
        label = row["impact"]
        if label not in ("helpful", "harmful", "neutral", "unknown"):
            raise ValueError("unknown impact")
        if label != "unknown" and (
            row["stage"] != "execution" or not row.get("paired_result") or not row.get("evidence")
        ):
            raise ValueError("missing corroboration")
        counts[k][label] += 1
    return counts
