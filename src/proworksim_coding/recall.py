"""Pre-decision recommendation candidates. No score, trace future, or mutable model state."""

from collections import Counter
import json
from .transfer_r2 import Ranker, terms
from .analogues import descriptor, similarity

SOFT = {
    "owner_active",
    "opening",
    "closing",
    "progress_gap",
    "multiple_requirements",
    "independent_scopes",
    "repeated",
    "blocked",
    "review_gap",
    "completion",
    "has_time",
}


def possible(c, s, facts):
    op = c["operation"]
    if op not in s["tools"]:
        return False
    if (
        op in ("END", "PAUSE", "REVISE_ASSIGNMENT", "ROUTE")
        and not any(k != "A" for k in s["organization"]["active"])
        and op != "REVISE_ASSIGNMENT"
    ):
        return False
    if op == "ROUTE" and not s["routable"]:
        return False
    if (
        "awaiting_peer" in c["requires"]
        and not {"peers", "awaiting_peer", "active_return", "has_time"} <= facts
    ):
        return False
    return set(c["requires"]) - SOFT <= facts


def marker(s):
    active = s["organization"]["active"]
    return (
        s["artifact"]["tree"],
        s["artifact"]["candidate"],
        tuple(
            sorted(
                (k, v.get("product"), v.get("input_case"), v.get("objective"))
                for k, v in active.items()
            )
        ),
        tuple(sorted((r["id"], r["tree"]) for r in s["owner_known"])),
        tuple(
            sorted(
                (p["member"], p["assignment"], p.get("latest_artifact"), p.get("last_receipt"))
                for p in s["organization"]["pending"]
            )
        ),
        tuple(
            sorted(
                set(s["facts"])
                & {"open_failure", "conflict", "pending_recheck", "no_current_check", "closing"}
            )
        ),
        tuple(sorted(s["routable"])),
    )


class Hybrid(Ranker):
    def propose(self, s, method, refs, seen):
        if method not in ("bm25", "hybrid"):
            raise ValueError(method)
        desc = descriptor(s)
        facts = set(desc[0])
        if "candidate" in facts and s["artifact"]["candidate"]:
            facts.add("candidate_exists")
        if "owner_changed" in facts:
            facts.add("owner_code_differs_from_base")
        if s.get("owner_assignment_changed") is True:
            facts.add("owner_assignment_changed")
        history = Counter()
        confidence = Counter()
        if method == "hybrid":
            similar = sorted(
                ((similarity(desc, d), key, yes, no) for key, d, yes, no in refs), reverse=True
            )[:7]
            for weight, _, yes, no in similar:
                if weight < 0.4:
                    continue
                for j in yes:
                    history[j] += weight**2
                    confidence[j] += 1
                for j in no:
                    history[j] -= 0.15 * weight**2
        words = set(
            terms(
                json.dumps(
                    [
                        s["task"]["requirements"],
                        s["task"]["issue"][:1000],
                        s["facts"],
                        s["organization"]["active"],
                        s["owner_known"],
                    ],
                    sort_keys=True,
                )
            )
        )
        ordered = []
        for j, c in enumerate(self.cards):
            if not possible(c, s, facts):
                continue
            d = self.docs[c["id"]]
            bm = sum(
                self.idf[w] * d[w] * 2.5 / (d[w] + 1.5 * (0.25 + 0.75 * sum(d.values()) / self.avg))
                for w in sorted(d.keys() & words)
            )
            exact = c["trigger"] in s["triggers"]
            soft = set(c["requires"]) & SOFT
            match = len(soft & facts) / len(soft) if soft else 0.0
            strength = bm / (bm + 5)
            if method == "bm25":
                if strength < 0.15:
                    continue
                value = strength
            else:
                # A missing soft signal never confirms an assumption. With no
                # judged analogues use the public condition and text path only.
                if refs and (not confidence[j] or history[j] <= 0):
                    continue
                if not refs and not exact and (not soft or not match or strength < 0.4):
                    continue
                value = history[j] + 0.23 * exact + 0.12 * match + 0.15 * strength
            ordered.append((round(value, 8), j))
        top = [j for _, j in sorted(ordered, reverse=True)[:3]]
        display = []
        ops = set()
        stamp = marker(s)
        for j in top:
            operation = self.cards[j]["operation"]
            if operation in ops or (method == "hybrid" and (j, stamp) in seen):
                continue
            ops.add(operation)
            display.append(j)
            if len(display) == 2:
                break
        return dict(top=top, display=display)
