"""Reconcile physical, logical and cached tokens with one shared ledger and both blind reviews."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organization_learning_v280 import ART, GEN, ROOT, read, save, rel, digest


def account():
    p = read(ART / "contracts.json")
    store = ROOT / p["opening_account"]["ledger"]
    stages = defaultdict(Counter)
    arms = defaultdict(Counter)
    with sqlite3.connect(f"file:{store}?mode=ro", uri=True) as db:
        paid, pending = db.execute(
            "SELECT coalesce(sum(case when status='settled' then amount end),0),coalesce(sum(case when status='reserved' then amount end),0) FROM calls"
        ).fetchone()
        for arm, status, tokens, amount, body in db.execute(
            "SELECT arm,status,tokens,amount,usage FROM calls WHERE arm GLOB 'v28[13]-*' OR arm GLOB 'osa-organization-learning-*'"
        ):
            stage = (
                "v283.1"
                if arm.startswith("v283-transport-check-")
                else next(s for s in ("v281", "v282", "v283") if s in arm)
            )
            if status != "settled":
                raise ValueError("Unreconciled stage request: " + status)
            u = json.loads(body)
            n = u["prompt_tokens"] + u["completion_tokens"]
            if n != tokens:
                raise ValueError("Physical ledger differs from provider")
            v = dict(
                calls=1,
                physical_tokens=n,
                logical_tokens=n,
                input=u["prompt_tokens"],
                output=u["completion_tokens"],
                cached_input=u.get("prompt_cache_hit_tokens", 0),
                nanoyuan=amount,
            )
            stages[stage].update(v)
            arms[arm].update(v)
    transport = read(ART / "v283/transport-qualification/results.json")["usage"]
    stages["v283.1"]["reused_original_tokens"] = transport["identical_original_tokens"]
    stages["v283.1"]["logical_tokens"] += transport["identical_original_tokens"]
    total = Counter()
    for v in stages.values():
        total.update(v)
    new = paid - p["opening_account"]["paid"]
    if new != total["nanoyuan"] or pending:
        raise ValueError("Funds not reconciled to stage scope")
    return dict(
        prior_paid=p["opening_account"]["paid"],
        authorized_opening_remaining=p["authorized_remaining"],
        gross_ceiling=p["ceiling"],
        total_paid=paid,
        protected=p["protected"],
        remaining=p["ceiling"] - paid,
        available=p["spending_ceiling"] - paid,
        pending=pending,
        stages=stages,
        arms=arms,
        total=total,
        shared_prefix_debit=0,
        counting="Metered DeepSeek physical calls only. Main-stage decisions have no jointly debited generation. The six post-trial transport branches reuse original responses; their logical use is shown separately with no new charge. Cached input is part of input. Codex reviewers' session usage is unavailable from this account.",
    )


def walltime(stage):
    folders = (
        [GEN / stage]
        if stage in ("v281", "v283")
        else [GEN / "v283-transport-check"]
        if stage == "v283.1"
        else []
    )
    folders += list((GEN / "decisions").glob(stage + "-*"))
    times = [
        (f.stat().st_mtime, f.with_name("response.json").stat().st_mtime)
        for folder in folders
        for f in folder.rglob("request.json")
        if f.with_name("response.json").is_file()
    ]
    if not times:
        return None
    beg = min(v[0] for v in times)
    end = max(v[1] for v in times)
    return dict(
        archived_request_pairs=len(times),
        utc_first=datetime.fromtimestamp(beg, timezone.utc).isoformat(),
        utc_last=datetime.fromtimestamp(end, timezone.utc).isoformat(),
        elapsed_seconds=round(end - beg, 1),
        basis="Stored first request to last response including gaps and concurrent calls, no Codex/SDK time.",
    )


def opening():
    root = ART / "v281"
    p = read(root / "results.json")
    numbers = {}
    for a in "ABCD":
        records = [read(f) for f in (root / "decisions" / a).glob("*.json")]
        legal = [r["native_graph"] for r in records if r.get("native_graph")]
        by = {}
        for name, review in p["reviewers"].items():
            ratings = [s["ratings"][a] for s in review["by_site"]]
            ds = [list(v["dimensions"].values()) for v in ratings]
            n = len(ds)
            by[name] = dict(
                executable_mean=sum(v["quality"] for v in ratings) / n,
                all_offered_raw_mean_bounds=[
                    sum(sum(x if x >= 0 else unknown for x in values) for values in ds) / n
                    for unknown in (0, 2)
                ],
                role_conflict=sum("role_conflict" in v["faults"] for v in ratings),
                waste=sum("clear_resource_waste" in v["faults"] for v in ratings),
            )
        numbers[a] = dict(
            total=len(records),
            native_valid=len(legal),
            third_member=sum(len(g["members"]) == 3 for g in legal),
            split=sum(len(g["packages"]) > 1 for g in legal),
            cards_shown=sum(bool(v["cards"]) for v in records),
            combinations=len({tuple(c["id"] for c in v["cards"]) for v in records}),
            review=by,
        )
    return numbers


def summary():
    stage = read(ART / "v283/results.json")
    previous = read(ART / "v282/cross-family.json")
    data = dict(
        account=account(),
        wallclock={s: walltime(s) for s in ("v281", "v282", "v283", "v283.1")},
        opening=opening(),
        decision_quality={k: v["effects"] for k, v in stage["reviewers"].items()},
        anomaly_consensus={
            k: previous[k]
            for k in (
                "agreement",
                "cohen_kappa",
                "concordant_confirmed",
                "concordant_normal",
                "unresolved",
            )
        },
        pilot=dict(
            launched=0, reason=stage["status"], budget_exhausted=False, official_task_scores=0
        ),
        sources={
            rel(f): digest(f)
            for f in (
                ART / "gate.json",
                ART / "live-sdk.json",
                ART / "v281/results.json",
                ART / "v281/access-replay.json",
                ART / "v282/cross-family.json",
                ART / "v282/reference-recovery/results.json",
                ART / "v283/results.json",
                ART / "v283/uptake-result.json",
                ART / "v283/native-diagnostics.json",
                ART / "v283/source-normalization-replay.json",
                ART / "v283/strategy-transport-replay.json",
                ART / "v283/transport-qualification/results.json",
                ART / "v283/transport-qualification/final.json",
            )
        },
    )
    if stage["status"] != "response_improvement_not_supported":
        raise ValueError("Re-evaluate pilot disposition from both reviews")
    save(ART / "summary.json", data)


if __name__ == "__main__":
    summary()
