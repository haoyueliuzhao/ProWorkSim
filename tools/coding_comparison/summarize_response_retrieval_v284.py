"""Audit denominators, blinded semantic scores, real wire exposure and the shared cash account."""

from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean
import json, sqlite3, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study_response_retrieval_v284 as study
import review_response_retrieval_v284 as blind
import prepare_native_external_anomalies_v286 as ext
from proworksim.software_response_retrieval_evidence import response_choices
from recover_anomaly_ballots_v282 import valid as valid_window
from organization_learning_v280 import ROOT, read, save, digest, identity

O = study.OUT
ratio = lambda a, b: a / b if b else None


def cross(votes, rec):
    cm = Counter((v, rec.get(k)) for k, v in votes.items() if rec.get(k) is not None)
    n = sum(cm.values())
    if not n:
        return dict(n=0)
    obs = sum(c for (a, b), c in cm.items() if a == b) / n
    expected = sum(
        sum(c for (a, b), c in cm.items() if a == s) * sum(c for (a, b), c in cm.items() if b == s)
        for s in set(votes.values()) | set(rec.values())
    ) / (n * n)
    return dict(
        n=n,
        agreement=obs,
        kappa=ratio(obs - expected, 1 - expected),
        matrix={str(a) + "/" + str(b): n for (a, b), n in cm.items()},
    )


def retrieval(rows, ref, selected):
    counts = Counter()
    sites = Counter()
    for r in rows:
        k = r["id"]
        shown = set(selected[k])
        v = ref[k]
        labels = v["labels"]
        for c, b in labels.items():
            counts[b + ("/shown" if c in shown else "/unshown")] += 1
        sites.update(
            eligible=1,
            nonempty=bool(shown),
            definite_empty=v["definite_empty"],
            correct_empty=v["definite_empty"] and not shown,
            cap_limited=v["tied_over_capacity"],
        )
    tp, fp, fn = (counts[k] for k in ("YES/shown", "NO/shown", "YES/unshown"))
    us = counts["UNKNOWN/shown"] + counts["DISAGREE/shown"]
    un = counts["UNKNOWN/unshown"] + counts["DISAGREE/unshown"]
    return dict(
        counts=counts,
        sites=sites,
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        empty_accuracy=ratio(sites["correct_empty"], sites["definite_empty"]),
        precision_all_assignment_bounds=[ratio(tp, tp + fp + us), ratio(tp + us, tp + fp + us)],
        recall_all_assignment_bounds=[ratio(tp, tp + fn + un), ratio(tp + us, tp + fn + us)],
    )


def quality_files(paths):
    votes = {}
    for f in paths:
        q = read(f)
        if votes.keys() & q.keys():
            raise ValueError("Duplicate quality ballots")
        for v in q.values():
            blind.Draft202012Validator(blind.quality_schema()).validate(v)
        votes.update(q)
    mapping = read(study.RUN / "quality-mapping.json")
    if votes.keys() != mapping.keys():
        raise ValueError("Missing site ballots")
    save(O / "codex-quality.json", votes)
    save(O / "released-mapping.json", mapping)
    save(
        O / "review-custody.json",
        dict(
            quality_files=[dict(hash=digest(f), sites=sorted(read(f))) for f in paths],
            cross_family="Each site reviewed in a separate-family masked context. Within Codex, the disjoint assignments are one vote per site.",
        ),
    )


def scores(d):
    if not d:
        return (None, [0, 8])
    vals = [d["scores"][k] for k in study.AXES]
    return (
        sum(vals) if min(vals) >= 0 else None,
        [sum(i if i >= 0 else u for i in vals) for u in (0, 2)],
    )


def quality(rows):
    mapping = read(O / "released-mapping.json")
    records = {r["id"]: r for r in rows}
    ds = read(O / "deepseek-quality.json")
    cx = read(O / "codex-quality.json")
    raw = read(O / "raw-semantics.json")
    rs = []
    usage = defaultdict(Counter)
    for k, meta in mapping.items():
        site = meta["site"]
        s = records[site]
        state = read(ROOT / s["input"])
        for label, arm in meta["labels"].items():
            rec = read(O / "decisions" / arm / (site + ".json"))
            ct = usage[arm]
            ph = rec["phases"]
            draft = next((p for p in ph if p["phase"] == "draft"), {})
            ct.update(
                sites=1,
                selected=bool(rec["selected"]),
                presented=bool(rec["selected"]) and any(p["shown"] == rec["selected"] for p in ph),
                first_received=draft.get("received") is True,
                first_native_tool=draft.get("native_tool") is True,
                first_valid=draft.get("schema_valid") is True,
                first_compiled=draft.get("compiled") is True,
                final_valid=rec["status"] == "valid",
                fallback=rec["status"] == "controller_fallback",
                technical_unknown=rec["status"] == "technical_unknown",
                changed_proposal=rec.get("choice") in state["candidates"],
                voluntary_abstain=rec.get("choice") == "ABSTAIN" and rec["status"] == "valid",
                keep=rec.get("choice") == "KEEP",
            )
            for dim, v in (rec["applicability"] or {}).items():
                label0 = read(O / "reference.json")[site]["labels"][dim]
                ct["applicable_cards_with_vote"] += 1
                if label0 in ("YES", "NO"):
                    ct["applicability_known"] += 1
                    ct["applicability_correct"] += v["label"] == label0
            row = dict(
                site=site,
                repo=s["repo"],
                task=s["task"],
                stratum=s["stratum"],
                arm=arm,
                valid=rec["status"] == "valid",
                changed=rec.get("choice") in state["candidates"],
                data={},
            )
            for who, v in (
                ("deepseek", ds.get(k, {}).get(label)),
                ("codex", cx[k][label]),
                ("first_semantic", raw[k]["votes"].get(label)),
            ):
                score, interval = scores(v)
                row["data"][who] = dict(
                    score=score, bounds=interval, unnecessary=(v or {}).get("unnecessary")
                )
            rs.append(row)
    out = {}
    for arm in usage:
        armrows = [r for r in rs if r["arm"] == arm]
        a = {}
        for who in ("deepseek", "codex", "first_semantic"):
            eligible = armrows if who == "first_semantic" else [r for r in armrows if r["valid"]]
            rate = [
                r["data"][who]["score"] for r in eligible if r["data"][who]["score"] is not None
            ]
            by = defaultdict(list)
            for r in armrows:
                interval = r["data"][who]["bounds"]
                by[r["repo"]].append(interval if who == "first_semantic" or r["valid"] else [0, 0])
            a[who] = dict(
                semantic_mean_rated=mean(rate) if rate else None,
                rated=len(rate),
                eligible=len(eligible),
                repository_equal_bounds=[
                    mean(mean(v[i] for v in g) for g in by.values()) for i in (0, 1)
                ],
                unnecessary_in_controls=sum(
                    r["changed"] and r["data"][who]["unnecessary"] == "YES"
                    for r in armrows
                    if r["stratum"] == "progress_control"
                ),
                unclear_in_controls=sum(
                    r["changed"] and r["data"][who]["unnecessary"] not in ("YES", "NO")
                    for r in armrows
                    if r["stratum"] == "progress_control"
                ),
            )
        out[arm] = a
    return dict(by_arm=usage, ratings=out, rows=rs)


def ledger():
    p = read(study.PLAN)
    start = p["opening_account"]["paid"]
    path = ROOT / p["opening_account"]["ledger"]
    results = defaultdict(Counter)
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        records = db.execute(
            "select arm,status,amount,tokens,usage from calls where arm glob 'v284-policy-*' or arm glob 'osa-retrieval-v284-*' or arm glob 'osa-external-v286-*'"
        )
        for arm, st, c, n, wire in records:
            if st != "settled":
                raise ValueError("Unsettled charge: " + st)
            u = json.loads(wire)
            v = results[arm]
            if u["prompt_tokens"] + u["completion_tokens"] != n:
                raise ValueError("Token discrepancy")
            v.update(
                calls=1,
                input=u["prompt_tokens"],
                output=u["completion_tokens"],
                cache=u.get("prompt_cache_hit_tokens", 0),
                tokens=n,
                nanoyuan=c,
            )
        paid, pending = db.execute(
            "select sum(case when status='settled' then amount else 0 end),sum(case when status in ('pending','reserved') then amount else 0 end) from calls"
        ).fetchone()
    total = Counter()
    totals = defaultdict(Counter)
    for a, v in results.items():
        total.update(v)
        totals["external_v286" if a.startswith("osa-external-v286") else "v284"].update(v)
    if paid - start != total["nanoyuan"] or pending:
        raise ValueError("Not closed against physical ledger")
    return dict(
        original_paid=start,
        paid=paid,
        pending=pending,
        stage=totals,
        roles=results,
        total=total,
        gross_remaining=p["gross"] - paid,
        protected=p["reserve"],
        available=p["gross"] - paid - p["reserve"],
        codex_metered_by_deepseek=False,
        generated_prefix_reuse=0,
    )


def external(file):
    votes = read(file)
    packets = read(ext.OUT / "holdout-packets.json")
    ds = read(ext.OUT / "holdout-reference.json")["rows"]
    if votes.keys() != packets.keys() or not all(
        valid_window(v, packets[k]) for k, v in votes.items()
    ):
        raise ValueError("Invalid external votes")
    save(ext.OUT / "independent-holdout.json", votes)
    pred = read(ext.OUT / "holdout-predictions.json")["rows"]
    e = []
    for k, v in votes.items():
        primary = ds[k]
        both = (
            primary["finding"] == v["finding"] == "CONFIRMED"
            and primary["family"] == v["family"]
            and bool(set(v["evidence"]) & set(primary["evidence"]) & set(packets[k]["focus_ids"]))
        )
        matched = both and any(
            h["pattern"] == v["family"] and set(h["observed"]) & set(v["evidence"]) for h in pred[k]
        )
        e.append(
            dict(
                site=k,
                confirmed=both,
                normal=primary["finding"] == v["finding"] == "NORMAL",
                detected=bool(matched),
                family=v["family"] if both else None,
                warranted=both and primary["change_warranted"] == v["change_warranted"] == "yes",
            )
        )
    types = {i["family"] for i in e if i["confirmed"]}
    hits = {i["family"] for i in e if i["detected"]}
    out = dict(
        agreement=cross(
            {k: v["finding"] for k, v in ds.items()}, {k: v["finding"] for k, v in votes.items()}
        ),
        independent_count=Counter(v["finding"] for v in votes.values()),
        primary_count=Counter(v["finding"] for v in ds.values()),
        confirmed=sum(i["confirmed"] for i in e),
        normal=sum(i["normal"] for i in e),
        detected=sum(i["detected"] for i in e),
        confirmed_types=sorted(types),
        detected_types=sorted(hits),
        type_coverage=ratio(len(hits), len(types)),
        rows=e,
        prospective_native_windows=0,
        official_task_scores=0,
    )
    save(ext.OUT / "cross-family.json", out)


def summary():
    p = read(study.PLAN)
    rows = p["rows"]
    reference = read(O / "reference.json")
    cards = read(O / "catalogue.json")
    auto = {k: v["cards"] for k, v in read(O / "automatic.json").items()}
    atlas = study.eng.memory.load(study.eng.LIBRARY, p["library"])
    ds = read(O / "deepseek-reference.json")
    cx = read(O / "codex-reference.json")
    agreement = cross(
        {(s, c): b["label"] for s, v in ds.items() for c, b in v.items()},
        {(s, c): b["label"] for s, v in cx.items() for c, b in v.items()},
    )
    current = retrieval(rows, reference, auto)
    q = quality(rows)
    release = {}
    for row in rows:
        s = read(ROOT / row["input"])
        release[row["id"]] = response_choices(atlas, s)
    cov = retrieval(rows, reference, {s: v["selected"] for s, v in release.items()})
    save(
        O / "development-retrieval-replay.json",
        dict(
            baseline=current,
            candidate=cov,
            selection=release,
            online_calls=0,
            source="Post-hoc development on v284 sites. Not independent confirmation and no change to formal R1.",
        ),
    )
    misses = []
    per = defaultdict(Counter)
    for row in rows:
        site = row["id"]
        s = read(ROOT / row["input"])
        menu = [{o["operation"] for o in x["operations"]} for x in s["candidates"].values()]
        for c, l in reference[site]["labels"].items():
            per[c][l + ("/shown" if c in auto[site] else "/unshown")] += 1
            if l == "YES" and c not in auto[site]:
                ops = set(cards[c]["L1"]["operations"]) - {"KEEP"}
                misses.append(
                    dict(
                        task=row["task"],
                        site=site,
                        card=c,
                        ops=sorted(ops),
                        exact_historical_bundle_feasible=not ops or any(ops <= m for m in menu),
                    )
                )
    worry = {
        w: q["ratings"]["R1"][w]["unnecessary_in_controls"]
        + q["ratings"]["R1"][w]["unclear_in_controls"]
        <= q["ratings"]["R0"][w]["unnecessary_in_controls"]
        for w in ("deepseek", "codex")
    }
    checks = dict(
        recall=current["recall"] is not None and current["recall"] >= p["gates"]["recall"],
        precision=current["precision"] is not None
        and current["precision"] >= p["gates"]["precision"],
        agreement=agreement["agreement"] >= p["gates"]["minimum_agreement"],
        normal=all(worry.values()),
        empty_identifiable=current["empty_accuracy"] is not None,
    )
    save(
        O / "results.json",
        dict(
            planned=40,
            repositories=len({r["repo"] for r in rows}),
            tasks=len({r["task"] for r in rows}),
            agreement=agreement,
            retrieval=current,
            per_card=per,
            missed=misses,
            by_stratum={
                s: retrieval([r for r in rows if r["stratum"] == s], reference, auto)
                for s in study.GROUPS
            },
            review=q,
            protocol_gates=checks,
            gate=all(checks.values()),
            official_scores=0,
            worker_executions=0,
            account=ledger(),
        ),
    )


if __name__ == "__main__":
    quality_files([Path(f) for f in sys.argv[1:4]])
    external(Path(sys.argv[4]))
    summary()
