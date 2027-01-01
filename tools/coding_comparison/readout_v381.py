"""Offline readout for action pairs, failure diagnostics and verifier admission."""

from collections import Counter
from inputs_v381 import ART, CACHE, read, fixed
from confirm_v379 import eligible


def diagnostic(tag):
    cards = read(CACHE / f"diagnostic-{tag}.json")
    ballots = [read(CACHE / f"diag-{tag}-{x}.json") for x in "ab"]
    assert cards.keys() == ballots[0].keys() == ballots[1].keys()
    votes = {k: [eligible(j[k]) for j in ballots] for k in cards}
    print(tag, Counter(tuple(v) for v in votes.values()))
    fixed(
        ART / f"diagnostic-{tag}-review.json",
        dict(a=ballots[0], b=ballots[1], votes=votes, scope="diagnostic, not promoted"),
    )


def quality():
    rows = {}
    initial = read(ART / "quality-review.json")
    tests = read(ART / "assertion-review.json")
    for k, r0 in read(ART / "shortlist.json").items():
        x = initial[k]
        row = dict(
            row=r0["row"],
            mechanism=x["mechanism"],
            alignment=x["alignment"],
            regressions=r0["regressions"],
            assertion=tests.get(k, {}).get("alignment"),
        )
        p = ART / f"control-{k}.json"
        if p.exists():
            c = read(p)
            row.update(
                repeated=c["repeatable"],
                empty_parsed=c["empty"]["parsed"],
                gold_parsed=c["gold"]["parsed"],
                gate=c["gate"],
            )
        row["ready_for_final_review"] = bool(
            row.get("gate") and row["assertion"] == "consistent" and row["mechanism"] == "match"
        )
        rows[k] = row
    print(
        "controlled",
        sum("gate" in x for x in rows.values()),
        "ready",
        [k for k, v in rows.items() if v["ready_for_final_review"]],
    )
    fixed(ART / "quality.json", rows)


def decisions():
    rows = read(ART / "decisions.json")["rows"]
    references = read(ART / "retrieval.json")["confirmation"]
    tags = read(ART / "labels.json")["consensus"]
    from retrieve_v379 import RULES

    paired = {}
    summary = {}
    for q, x in sorted(references.items()):
        conf = read(CACHE / f"decisions/{q}A.json")
        import json

        payload = json.loads(conf["messages"][1]["content"])
        offered = [RULES[i].split()[0] for i in rows[q + "A"]["advice"]]
        ref = set(tags[q]["yes"])
        label = (
            "hit"
            if ref.intersection(rows[q + "A"]["advice"])
            else "other"
            if offered
            else "identical"
        )
        info = {}
        for arm in "BA":
            case = rows[q + arm]
            verdict = case["action"]
            op = verdict["operation"] if verdict else None
            jobs = []
            if op in ("REVISE_ASSIGNMENT", "ADD_MEMBER"):
                args = verdict["arguments"]
                jobs = [(it["job"], it["input_case"]) for it in args.get("assignments", [args])]
            current = {
                (v["task"].get("focus"), v["task"].get("input_case"))
                for m, v in payload["members"].items()
                if m != "A" and v["status"] == "active"
            }
            info[arm] = dict(
                operation=op,
                status=case["status"],
                same_as_offered=op in offered if offered else None,
                proposed_scopes=len(jobs),
                additional_scopes=len(set(jobs) - current),
            )
            for group in (label, x["group"], "all"):
                c = summary.setdefault(group, {}).setdefault(arm, Counter())
                c.update(
                    dict(
                        n=1,
                        valid=int(bool(verdict)),
                        matching=int(op in offered),
                        scope_proposals=len(jobs),
                        new_scopes=len(set(jobs) - current),
                        new_scope_decisions=int(bool(set(jobs) - current)),
                        tokens=case["total"],
                    )
                )
        paired[q] = dict(tag=label, offered=offered, group=x["group"], result=info)
    out = {k: {a: dict(w) for a, w in v.items()} for k, v in summary.items()}
    fixed(ART / "decision-impact.json", dict(by_group=out, rows=paired))
    print(out["all"])


if __name__ == "__main__":
    import sys

    if sys.argv[1] == "diag":
        diagnostic(sys.argv[2])
    elif sys.argv[1] == "quality":
        quality()
    else:
        decisions()
