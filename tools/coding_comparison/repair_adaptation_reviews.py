"""Resolve missing structured labels without reopening accepted independent judgments."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_adaptation_windows as review
from adaptation_campaign import GEN, identity, jobs, paid, read, save

OUT = review.DEST / "reconciled"


def run():
    idx, packets = review.reference()
    old = {
        k: v
        for s in ("discovery", "revision", "holdout")
        for k, v in read(review.DEST / (s + ".json")).items()
    }
    dest = OUT / "protocol.json"
    pending = {
        role: sorted(k for k, r in old.items() if not r[field])
        for role, field in (("reader-A", "first"), ("reader-B", "second"))
    }
    if not dest.exists():
        save(
            dest,
            dict(
                missing=pending,
                criteria="Re-present each incomplete original review to its own reviewer with the exact opaque event IDs. Accepted first-pass rows never rejudged. Reconcile adjudications only if independent evidence supplied to the judge changed or was unavailable. Separate protocol, same underlying budget; no outcome or detector access.",
            ),
        )
    elif read(dest)["missing"] != pending:
        raise ValueError("Changed initial reviews")

    def fix(args):
        role, k = args
        order = sorted(packets, key=lambda v: identity([role, v]))
        n = order.index(k) // 4 * 4
        group = order[n : n + 4]
        body = None
        path = GEN / "decisions" / role / identity([role, group])[:20] / "record.json"
        if path.exists():
            body = next(
                (x for x in read(path).get("answer", {}).get("labels", []) if x.get("id") == k),
                None,
            )
        p = packets[k]
        system = (
            review.PROMPTS[role]
            + " Return one label. Copy id and event ids exactly, quoting individual eN identifiers. A missing legal menu does not by itself prove failure."
        )
        res = paid(
            role + "-format",
            k,
            system,
            dict(window=p, your_prior_row=body, allowed_event_ids=[e["id"] for e in p["events"]]),
            review.LABEL,
            output=1200,
        )
        label = res.get("answer")
        return dict(
            role=role,
            id=k,
            label=label if label and label["id"] == k and review.validate(label, p) else None,
        )

    repairs = jobs([(role, k) for role, ks in pending.items() for k in ks], fix)
    fields = {"reader-A": "first", "reader-B": "second"}
    changed = set()
    for rec in repairs:
        if rec.get("label"):
            old[rec["id"]][fields[rec["role"]]] = rec["label"]
            changed.add(rec["id"])
    agree = {
        k
        for k, r in old.items()
        if r["first"] and r["second"] and all(r["first"][a] == r["second"][a] for a in review.AXES)
    }
    needed = {k for k, v in old.items() if k not in agree and (k in changed or not v["third"])}

    def adjudicate(k):
        res = paid(
            "adjudicator-reconciled",
            k,
            review.PROMPTS["adjudicator"] + " Copy id and individual eN event identifiers exactly.",
            dict(window=packets[k], prior_views=[old[k][x] for x in fields.values() if old[k][x]]),
            review.LABEL,
            output=1200,
        )
        label = res.get("answer")
        return k, label if label and label["id"] == k and review.validate(
            label, packets[k]
        ) else None

    for item in jobs(sorted(needed), adjudicate):
        if isinstance(item, tuple):
            old[item[0]]["third"] = item[1]
    for k, r in old.items():
        if k in agree:
            r["provenance"] = "two_reader_agreement"
            r["label"] = dict(
                r["first"],
                evidence_ids=sorted(set(r["first"]["evidence_ids"] + r["second"]["evidence_ids"])),
            )
        elif r.get("third"):
            r["provenance"] = "adjudicated"
            r["label"] = r["third"]
        else:
            r["provenance"] = "unavailable"
            r["label"] = dict(
                id=k,
                finding="UNKNOWN",
                scope="unknown",
                layer="unknown",
                seed="UNKNOWN",
                owner_can_handle="unknown",
                intervention_warranted="unknown",
                evidence_ids=[],
                reason="unresolved reference",
            )
    for part in ("discovery", "revision", "holdout"):
        save(
            OUT / (part + ".json"),
            {v["id"]: old[v["id"]] for v in idx["windows"] if v["split"] == part},
        )
    pairs = [r for r in old.values() if r["first"] and r["second"]]
    n = len(pairs)
    obs = sum(v["first"]["finding"] == v["second"]["finding"] for v in pairs) / n if n else None
    chance = (
        sum(
            sum(v["first"]["finding"] == x for v in pairs)
            * sum(v["second"]["finding"] == x for v in pairs)
            for x in ("CONFIRMED", "NORMAL", "UNKNOWN")
        )
        / n**2
        if n
        else None
    )
    save(
        OUT / "receipt.json",
        dict(
            windows=len(old),
            reader_A=sum(bool(r["first"]) for r in old.values()),
            reader_B=sum(bool(r["second"]) for r in old.values()),
            paired=n,
            finding_agreement=obs,
            finding_cohen_kappa=(obs - chance) / (1 - chance) if n and chance != 1 else None,
            all_axes_agreement=len(agree),
            adjudicated=sum(v["provenance"] == "adjudicated" for v in old.values()),
            unknown_transport_or_format=sum(v["provenance"] == "unavailable" for v in old.values()),
        ),
    )


if __name__ == "__main__":
    run()
