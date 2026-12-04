"""Constrain identifiers only for the remaining incomplete independent ratings; preserve original judgments."""

from copy import deepcopy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import review_adaptation_windows as rev
from adaptation_campaign import jobs, paid, read, save


def run():
    _, windows = rev.reference()
    prior = rev.DEST / "reconciled"
    out = rev.DEST / "final"
    by = {p: read(prior / (p + ".json")) for p in ("discovery", "revision", "holdout")}
    todo = [
        (p, k, role)
        for p, rows in by.items()
        for k, r in rows.items()
        for role in ("first", "second")
        if not r[role]
    ]
    save(
        out / "protocol.json",
        dict(
            slots=todo,
            rule="One ID-constrained format repair per still missing first/second label, no access to any other opinion. Revisit adjudication only for the affected disagreements or missing adjudications. Inadequate evidence is UNKNOWN.",
        ),
    )

    def ask(item):
        part, k, position = item
        w = windows[k]
        role = {"first": "reader-A", "second": "reader-B", "third": "adjudicator"}[position]
        schema = deepcopy(rev.LABEL)
        schema["properties"]["id"] = {"type": "string", "enum": [k]}
        schema["properties"]["evidence_ids"]["items"] = {
            "type": "string",
            "enum": [e["id"] for e in w["events"]],
        }
        material = {"window": w, "allowed_evidence_ids": [e["id"] for e in w["events"]]}
        if position == "third":
            material["independent_views"] = [
                by[part][k][v] for v in ("first", "second") if by[part][k][v]
            ]
        a = paid(
            role + "-identifiers",
            k,
            rev.PROMPTS[role]
            + " CONFIRMED requires a factual event, its layer and seed or OUTSIDE. For NORMAL use NONE; if uncertain use UNKNOWN.",
            material,
            schema,
            output=1500,
        ).get("answer")
        return part, k, position, a if a and rev.validate(a, w) else None

    updated = set()
    for ans in jobs(todo, ask):
        if isinstance(ans, tuple) and ans[3]:
            part, k, v, a = ans
            by[part][k][v] = a
            updated.add(k)
    judges = []
    for part, rows in by.items():
        for k, v in rows.items():
            first, second = v["first"], v["second"]
            if first and second and all(first[a] == second[a] for a in rev.AXES):
                v["provenance"] = "two_reader_agreement"
                v["label"] = dict(
                    first, evidence_ids=sorted(set(first["evidence_ids"] + second["evidence_ids"]))
                )
            elif k in updated or not v.get("third") and v["provenance"] == "unavailable":
                judges.append((part, k, "third"))
    for ans in jobs(judges, ask):
        if not isinstance(ans, tuple):
            continue
        part, k, _, a = ans
        v = by[part][k]
        v["third"] = a
        v["provenance"] = "adjudicated" if a else "unavailable"
        v["label"] = a or dict(
            id=k,
            finding="UNKNOWN",
            scope="unknown",
            layer="unknown",
            owner_can_handle="unknown",
            intervention_warranted="unknown",
            seed="UNKNOWN",
            evidence_ids=[],
            reason="unresolved",
        )
    for part, rows in by.items():
        save(out / (part + ".json"), rows)
    all_rows = [v for rows in by.values() for v in rows.values()]
    pairs = [v for v in all_rows if v["first"] and v["second"]]
    n = len(pairs)
    obs = sum(v["first"]["finding"] == v["second"]["finding"] for v in pairs) / n
    expected = (
        sum(
            sum(v["first"]["finding"] == x for v in pairs)
            * sum(v["second"]["finding"] == x for v in pairs)
            for x in ("CONFIRMED", "NORMAL", "UNKNOWN")
        )
        / n**2
    )
    save(
        out / "receipt.json",
        dict(
            windows=len(all_rows),
            reader_A=sum(bool(v["first"]) for v in all_rows),
            reader_B=sum(bool(v["second"]) for v in all_rows),
            paired=n,
            finding_agreement=obs,
            kappa=(obs - expected) / (1 - expected) if expected < 1 else None,
            agreed=sum(v["provenance"] == "two_reader_agreement" for v in all_rows),
            adjudicated=sum(v["provenance"] == "adjudicated" for v in all_rows),
            reference_unavailable=sum(v["provenance"] == "unavailable" for v in all_rows),
        ),
    )


if __name__ == "__main__":
    run()
