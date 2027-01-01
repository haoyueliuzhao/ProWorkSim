"""Case-based retrieval over public observations, without updating model weights."""

from collections import Counter
from .transfer_r2 import terms


def descriptor(s):
    facts = set(s["facts"])
    a = s["recent"]["A"]
    if a["status"] in ("investigating", "new_result") and (a["steps"] or a["edits"]):
        facts.add("owner_active")
    peers = [v for k, v in s["organization"]["active"].items() if k != "A"]
    distinct = {(v.get("product"), v.get("input_case")) for v in peers}
    if len(distinct) >= 2:
        facts.add("distinct_work")
    requirements = [set(terms(v)) for v in s["task"]["requirements"].values()]
    if any(
        len(x - y) >= 4 and len(y - x) >= 4 and len(x & y) < 0.45 * len(x | y)
        for x in requirements
        for y in requirements
    ):
        facts.add("independent_scopes")
    return (
        facts,
        set(s["triggers"]),
        set(s["tools"]),
        {v.get("product", "owner") for v in s["organization"]["active"].values()},
        {a["status"], *s["evidence"]["signals"]},
        {("current" if r["tree"] == s["artifact"]["tree"] else "other") for r in s["owner_known"]},
    )


def similarity(a, b):
    return sum(len(x & y) / max(1, len(x | y)) for x, y in zip(a, b)) / len(a)


def can_offer(c, s, facts):
    if c["operation"] not in s["tools"] or not set(c["requires"]) <= facts:
        return False
    if "opening" in facts or c["trigger"] == "start":
        return "opening" in facts and c["trigger"] == "start"
    if c["operation"] == "ROUTE" and not s["routable"]:
        return False
    if c["trigger"] == "closing" and "closing" not in facts:
        return False
    if c["trigger"] == "completion" and "completion" not in facts:
        return False
    if c["trigger"] == "patch" and "fresh_draft" not in facts:
        return False
    if c["trigger"] == "report" and not {"recent_report", "has_report"} & facts:
        return False
    if (
        c["trigger"] == "review_gap"
        and not {"review_gap", "no_current_check", "pending_recheck"} & facts
    ):
        return False
    if c["trigger"] == "candidate" and "candidate" not in facts:
        return False
    return True


def rank(cards, s, peers, history, mode):
    desc = descriptor(s)
    facts = desc[0]
    if mode == "cases":
        neighbors = sorted(
            ((similarity(desc, old), key, yes, no) for key, old, yes, no in peers), reverse=True
        )
        neighbors = [row for row in neighbors if row[0] >= 0.40][:7]
    elif mode == "frequency":
        neighbors = [(1, key, yes, no) for key, _, yes, no in peers]
    else:
        raise ValueError("unknown method")
    score = Counter()
    support = Counter()
    for weight, _, yes, no in neighbors:
        for j in yes:
            score[j] += weight**2
            support[j] += 1
        for j in no:
            score[j] -= 0.15 * weight**2
    seen = Counter(j for _, items in history for j in items)
    tree = s["artifact"]["tree"]
    blocked = {
        j
        for i, (version, items) in enumerate(history)
        for j in items
        if version == tree or i >= len(history) - 2 or seen[j] >= 2
    }
    ordered = []
    for j, c in enumerate(cards):
        if j in blocked or not can_offer(c, s, facts) or not support[j] or score[j] <= 0:
            continue
        ordered.append((score[j] * (1.25 if c["trigger"] in s["triggers"] else 1), j))
    top = [j for _, j in sorted(ordered, reverse=True)[:3]]
    shown = []
    groups = set()
    for j in top:
        if cards[j]["operation"] in groups:
            continue
        shown.append(j)
        groups.add(cards[j]["operation"])
        if len(shown) == 2:
            break
    return dict(top=top, display=shown)


def revision(s):
    # A new need may appear on an unchanged tree. Avoid reacting to step numbers and clock ticks.
    return (
        s["artifact"]["tree"],
        tuple(
            sorted(
                (k, v.get("product"), v.get("input_case"))
                for k, v in s["organization"]["active"].items()
            )
        ),
        tuple(sorted((x["id"], x["tree"]) for x in s["owner_known"])),
        tuple(
            sorted(
                set(s["facts"])
                & {"pending_recheck", "open_failure", "conflict", "closing", "no_current_check"}
            )
        ),
    )


def display_on_change(raw, state, seen):
    k = revision(state)
    fresh = [i for i in raw["display"] if (i, k) not in seen]
    seen.update((i, k) for i in fresh)
    return dict(top=raw["top"], display=fresh)
