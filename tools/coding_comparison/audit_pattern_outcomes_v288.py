"""Account for shared-prefix use and secondary mismatch observations. No hidden grading."""

from collections import Counter, defaultdict
from pathlib import Path
import json
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect_pattern_sites_v288 import OUT, PLAN
from organization_learning_v280 import ROOT, read, save, digest, identity
from proworksim.software_graph_mismatch_candidates import candidates
from proworksim import software_organization_pattern_index as idx


def account():
    plan = read(PLAN)
    start = plan["opening_account"]["paid"]
    by = defaultdict(Counter)
    per_task = defaultdict(Counter)
    with sqlite3.connect(
        f"file:{ROOT / plan['opening_account']['ledger']}?mode=ro", uri=True
    ) as db:
        actual, pending = db.execute(
            "select sum(case when status='settled' then amount else 0 end),sum(case when status in ('pending','reserved') then amount else 0 end) from calls"
        ).fetchone()
        for arm, task, status, tokens, amount, usage in db.execute(
            "select arm,task,status,tokens,amount,usage from calls where arm='v288-prefix' or arm glob 'osa-index-v288-*' or arm glob 'v288-adjudicated-*'"
        ):
            if status != "settled":
                raise ValueError("Unsettled request")
            u = json.loads(usage)
            if u["prompt_tokens"] + u["completion_tokens"] != tokens:
                raise ValueError("Cost mismatch")
            stats = dict(
                physical_calls=1,
                physical_tokens=tokens,
                input=u["prompt_tokens"],
                output=u["completion_tokens"],
                cache=u.get("prompt_cache_hit_tokens", 0),
                nanoyuan=amount,
            )
            by[arm].update(stats)
            if arm == "v288-prefix":
                per_task[task].update(stats)
    total = Counter()
    for v in by.values():
        total.update(v)
    return dict(
        groups=by,
        prefix_by_task=per_task,
        total=total,
        paid=actual,
        start=start,
        pending=pending,
        spend_cap=plan["spending_ceiling"],
        batch_remaining=45_000_000_000 - total["nanoyuan"],
        unrelated_account_change=actual - start - total["nanoyuan"],
        shared_prefix_count=len(per_task),
        gross_remaining=read(ROOT / "artifacts/osa-conditional-organization-v280/contracts.json")[
            "ceiling"
        ]
        - actual,
        protected=read(ROOT / "artifacts/osa-conditional-organization-v280/contracts.json")[
            "protected"
        ],
        available_after_protection=read(
            ROOT / "artifacts/osa-conditional-organization-v280/contracts.json"
        )["spending_ceiling"]
        - actual,
        logical_including_four_prefix_assignments=total["physical_tokens"]
        + 3 * by["v288-prefix"]["physical_tokens"],
        interpretation="Four arms share a single physical prefix. Incremental card budgets are separate estimates, not additional charged model input. Codex reviewer resource use is not metered here.",
    )


def run():
    root = OUT / "v288"
    p = read(PLAN)
    reg = read(OUT / "v287/registry.json")
    bank = read(ROOT / reg["objects"])
    quality = read(root / "results.json")
    rows = []
    ct = Counter()
    mis = Counter()
    shapes = Counter()
    cleanup = []
    counter = defaultdict(Counter)
    for r in p["rows"]:
        f = root / "prefix-receipts-r1" / (str(r["index"]) + ".json")
        rec = read(f)
        ct[rec["status"]] += 1
        if rec.get("cleanup"):
            cleanup.append(rec)
        if not rec["capture"]:
            continue
        sf = root / "states" / (str(r["index"]) + ".json")
        s = read(sf)
        assert identity(s) == rec["capture"]["state"]
        pr = read(root / "predictions" / (str(r["index"]) + ".json"))
        assert pr["original_state"] == identity(s)
        known = [k for k, e in bank["episodes"].items() if e["repo"] == r["repo"]]
        hits = candidates(s)
        mis.update(v["category"] for v in hits)
        for a in pr["arms"]:
            v = pr["arms"][a]
            counter[a].update(
                sites_with_memory=bool(v["hits"]),
                pre_cap=v["returned_before_budget"],
                shown=len(v["hits"]),
                cut_by_tokens=v["returned_before_budget"] - len(v["hits"]),
            )
            for h in v["hits"]:
                if h["case"] in known or h["operations"] != idx.bind(s, h["choice"])["operations"]:
                    raise ValueError("Cross-repository or candidate mismatch")
                counter[a]["validated_choices"] += 1
                shapes[tuple(o["dimension"] for o in h["operations"])] += 1
        rows.append(
            dict(
                task=r["instance_id"],
                repo=r["repo"],
                step=rec["capture"]["opportunity"],
                families=sorted({idx.family(c["operations"]) for c in s["candidates"].values()}),
                exclusion_count=len(known),
                point=pr["site"],
                native_version=s["organization_graph"]["version"],
                mismatch_candidates=hits,
            )
        )
    matrix = quality["ballot_matrix"]
    n = sum(matrix.values())
    agreement = sum(v for k, v in matrix.items() if k.split("/")[0] == k.split("/")[1])
    cats = {"YES", "NO", "UNKNOWN"}
    expected = (
        sum(
            sum(v for k, v in matrix.items() if k.split("/")[0] == c)
            * sum(v for k, v in matrix.items() if k.split("/")[1] == c)
            for c in cats
        )
        / n**2
        if n
        else None
    )
    kappa = ((agreement / n) - expected) / (1 - expected) if n and expected != 1 else None
    save(
        OUT / "v290/prospective.json",
        dict(
            rows=rows,
            count=len(rows),
            category_counts=mis,
            sites_with_candidates=sum(bool(r["mismatch_candidates"]) for r in rows),
            mutation_count=0,
            strict_anomaly_labels=None,
            scope="Early authentic native states; passive mismatch candidates, no claim that every hit warrants intervention. Family suitability in v288 is a different endpoint.",
        ),
    )
    save(
        OUT / "summary.json",
        dict(
            v287=reg["revision"],
            engineering=digest(OUT / "v287/qualification.json"),
            v288_results=digest(root / "results.json"),
            statuses=ct,
            cleanup_errors=cleanup,
            panel_repo=Counter(r["repo"] for r in p["rows"]),
            actual_cut=Counter(r["step"] for r in rows),
            exposure=counter,
            reference=dict(total=n, agreement=agreement / n if n else None, kappa=kappa),
            v288_gate=quality["gate"],
            measurement_unit="native family, each distinct family per site counted once even if two alternatives share it",
            future=dict(v289_activated=0, v291_activated=0, training=False, cn=False),
            account=account(),
        ),
    )


if __name__ == "__main__":
    run()
