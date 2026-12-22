"""Paired by issue and seed; absent assessments and ungraded endpoints are not failures."""

from collections import Counter, defaultdict
from statistics import mean

from measure_v3562 import cell, aggregate
from measure_v351 import load


def coverage(events, term):
    first = {}
    exposure = {}
    c = Counter()
    evidence = []
    for e in events:
        m = e["actor"]
        tag = e["event_type"]
        if tag == "initial_assessment":
            assert m not in first
            first[m] = e["event_id"]
            c[e["status"]] += 1
            if e["status"] == "frozen":
                c["claimed_counterexamples"] += int(bool(e["assessment"]["counterexample"].strip()))
        if tag in ("presented", "attachment_presented", "review_import"):
            exposure.setdefault(m, e["event_id"])
        if tag == "review_import":
            c["imported" if e["status"] == "verified_tree" else "unavailable"] += 1
        if tag == "artifact_review":
            r = e["result"]
            ref = r.get("reference", {})
            valid = all(x.get("tests") and x["status"] in ("passed", "failed") for x in (r, ref))
            c["reviews"] += 1
            c["compared"] += int(valid)
            c["on_export"] += int(valid and r["tree"] == term["tree"])
            c["outcome_difference"] += int(valid and ref["status"] != r["status"])
        if tag == "review_presented":
            c["owner_review_receipts"] += int(m == "A")
        if tag == "assessment_note" and e["target"]:
            c["dispositions"] += 1
            c["changed_claims"] += int(e["assessment"]["changed"] is True)
        if tag in (
            "initial_assessment",
            "assessment_note",
            "artifact_review",
            "review_presented",
            "attachment_presented",
            "send",
            "presented",
            "check_result",
            "private_snapshot",
            "owner_seal",
        ):
            evidence.append(e["event_id"])
    return dict(
        counts=c,
        first=first,
        first_delivery=exposure,
        early=[m for m, idx in exposure.items() if m not in first or idx <= first[m]],
        audit_events=evidence,
    )


def compare(rows):
    groups = defaultdict(dict)
    for r in rows:
        if r.get("complete") and r["code"] is not None:
            groups[r["task"], r["seed"]][r["group"]] = r
    output = {}
    prefix = "C" if any(x["arm"].startswith("C") for x in rows) else "B"
    for i, j in ((2, 1), (1, 0), (2, 0)):
        a, b = prefix + str(i), prefix + str(j)
        issues = defaultdict(list)
        for (iid, seed), d in groups.items():
            if a not in d or b not in d:
                continue
            issues[iid].append(
                dict(
                    seed=seed,
                    **{k: int(d[a][k]) - int(d[b][k]) for k in ("tokens", "code", "success")},
                )
            )
        full = [v for v in issues.values() if len(v) == 2]
        output[a + "-" + b] = dict(
            by_issue=issues,
            both_seeds_issues=len(full),
            mean_delta={
                k: mean(mean(x[k] for x in matched) for matched in full) if full else None
                for k in ("tokens", "code", "success")
            },
        )
    return output


def measure(root, plan):
    rows = []
    groups = defaultdict(list)
    counts = defaultdict(Counter)
    errors = []
    pending = []
    for iid, key in plan["jobs"]:
        folder = root / "generation" / key / iid
        try:
            r = cell(root, iid, key, plan)
            if r["complete"]:
                r.pop("facts")
                meta = load(folder / "arm.json")
                if "shared_prefix" in meta:
                    r.update(
                        common_prefix=meta["shared_prefix"],
                        prefix_plus_tail=meta["shared_prefix"] + r["tokens"],
                        point=meta["point"],
                    )
                facts = coverage(load(folder / "timeline.json"), load(folder / "terminal.json"))
                if r["group"] in ("B1", "B2") and facts["early"]:
                    errors.append([iid, key, "exposure_before_checkpoint"])
                facts["boundary"] = (folder / "before_exchange.json").exists()
                counts[r["group"]].update(facts["counts"])
                pending.append(
                    dict(
                        task=iid,
                        arm=key,
                        events=facts["audit_events"],
                        valid_nonduplicate=None,
                        valid_total=None,
                        independent_evidence=None,
                        considered=None,
                        semantic_agreement=None,
                        independent_counterexample=None,
                        unjustified_disagreement=None,
                        relevance_after_unblinding=None,
                        new_decision_due_to_evidence=None,
                    )
                )
                r["protocol"] = facts
                groups[r["group"]].append(r)
        except Exception as exc:
            errors.append([iid, key, type(exc).__name__, str(exc)[:180]])
            r = dict(task=iid, arm=key, complete=False)
        rows.append(r)
    return dict(
        rows=rows,
        issues=errors,
        behavior=counts,
        paired=compare(rows),
        closed={k: aggregate(v) for k, v in groups.items() if v},
        adjudication=pending,
        pending_review=[
            "hypothesis_semantics",
            "non_duplicate_valid_evidence",
            "actual_use",
            "unsupported_disagreement",
            "official_relevance",
            "marginal_benefit",
        ],
    )
