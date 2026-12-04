"""Prospective blind confirmation of the final detector on previously unused multi-member task identities."""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_coordination_observer as first
import validate_coordination_transfer as second
from adaptation_campaign import ROOT, account, digest, identity, read, rel, repo, save
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_open_anomalies import actionable_seeds

OUT = first.ART / "final"
PLAN = OUT / "protocol.json"
DATA = first.GEN / "final-confirmation"
V = first.VERSION + "-final"
SALT = "public-scoped-refusals-independent-validation"
predict = clone_function(first.predict, {**vars(first), "seeds": actionable_seeds})


def native_actions(w):
    source = ROOT / w["source"]
    if digest(source) != w["sha256"]:
        raise ValueError("Stored native archive changed")
    raw = read(source)
    return (raw["managed_boundary"] if w.get("embedded_boundary") else raw)["outcomes"]


def sample(excluded):
    choices = defaultdict(list)
    for version, name in ((131, "fixed-organization-50-r1"), (142, "role-pilot40-r1")):
        for f in sorted(
            (ROOT / "runs" / f"software-benchmark-v{version}" / name / "episodes").glob(
                "*/result.json"
            )
        ):
            row = read(f)
            t = row.get("instance_id")
            members = row.get("fixed_members") or []
            if (
                not t
                or t in excluded
                or (row.get("known_actual_tokens") or 0) <= 0
                or len(members) < 2
            ):
                continue
            actions = (row.get("managed_boundary") or {}).get("outcomes", [])
            if (
                len(actions) >= 8
                and len({x.get("worker_id") for x in actions if x.get("decision")}) >= 2
            ):
                choices[t].append((version, identity([SALT, rel(f)]), f))
    pools = {}
    rich = {}
    for task, v in choices.items():
        _, _, f = min(v, key=lambda row: (-row[0], row[1]))
        defn = dict(
            task=task,
            repository=repo(task),
            source=rel(f),
            sha256=digest(f),
            embedded_boundary=True,
        )
        raw = native_actions(defn)
        all_rows = []
        candidates = set()
        for pos in range(0, len(raw) - 3, 8):
            hi = min(len(raw), pos + 8)
            k = identity([SALT, rel(f), pos, hi])[:18]
            w = dict(defn, id=k, first=pos + 1, last=hi)
            all_rows.append(w)
            facts = first.events(w, raw, first.projection.public_action)
            if any(
                e["status"] == "refused"
                and e["tool"] in second.ORGANIZATION_TOOLS
                or e["tool"] == "work_readiness"
                and e.get("not_ready")
                for e in facts
            ):
                candidates.add(k)
        pools[task] = sorted(all_rows, key=lambda w: identity([SALT, w["id"]]))
        rich[task] = [w for w in pools[task] if w["id"] in candidates]
    natural = first.round_robin(pools, 32)
    exclude = {w["id"] for w in natural}
    stress = first.round_robin(
        {t: [w for w in ws if w["id"] not in exclude] for t, ws in rich.items()}, 24
    )
    return [
        dict(w, split=s)
        for s, rows in (("fresh_random", natural), ("fresh_refusal", stress))
        for w in rows
    ]


def freeze():
    if PLAN.exists():
        return read(PLAN)
    first_plan = read(first.PLAN)
    second_plan = read(second.PLAN)
    previous = first_plan["historical"] + first_plan["fresh"] + second_plan["fresh"]
    excluded = {w["task"] for w in previous}
    fresh = sample(excluded)
    if not fresh or excluded & {w["task"] for w in fresh}:
        raise ValueError("No independent panel")
    material = [
        Path(__file__),
        Path(first.__file__),
        Path(first.coordination.__file__),
        Path(first.projection.__file__),
        ROOT / "src/proworksim/software_open_anomalies.py",
        ROOT / "src/proworksim/software_osa_events_v264.py",
        ROOT / "src/proworksim/software_assignment_policy.py",
        ROOT / "tools/coding_comparison/run_adaptation_pilot_v279.py",
        ROOT / "tools/coding_comparison/adaptation_runtime.py",
    ]
    p = dict(
        first_plan,
        historical=[],
        fresh=fresh,
        version=V,
        seed=SALT,
        opening_account=account(),
        spending_ceiling=first_plan["spending_ceiling"],
        frozen_at=datetime.now(timezone.utc).isoformat(),
        reference_exists_at_freeze=(OUT / "blind-reference.json").exists(),
        implementation={rel(f): digest(f) for f in material},
        excluded_task_count=len(excluded),
        selection=dict(
            versions=[131, 142],
            require_multi_member=True,
            random_max=32,
            stress_max=24,
            rule="One real multi-member episode per novel task. Latest protocol, hash tie break. Non-overlapping windows and separate stress stratum with at least one refused organization action or explicitly unready work. No score, label, detector output or other split's task used.",
        ),
        revision="Track a repeated, explicit prerequisite for adoption of the same patch by the same reviewer. Give an identified package owner one opportunity (at most two subsequent team turns) to open the blocked channel. A lone upstream-readiness observation is retained, and requires corroboration before escalation. Raw facts and recovery remain visible; past emitted alerts are never erased.",
    )
    save(PLAN, p)
    return p


def capture(p):
    if (OUT / "predictions.json").exists() and (OUT / "blind-packets.json").exists():
        return
    if any(digest(ROOT / k) != h for k, h in p["implementation"].items()):
        raise ValueError("Frozen sources changed")
    preds = {}
    packets = {}
    files = {}
    for w in p["fresh"]:
        if w["source"] not in files:
            files[w["source"]] = native_actions(w)
        raw = files[w["source"]]
        facts = first.events(w, raw, first.projection.public_action)
        previous = first.events(w, raw, first.legacy_action)
        packets[w["id"]] = dict(
            id=w["id"], events=[{k: v for k, v in e.items() if k != "command_id"} for e in facts]
        )

        def hits(events):
            return [dict(pattern=k, observed=ids) for k, ids in first.seeds(events)]

        preds[w["id"]] = dict(
            **predict(facts),
            previous=hits(previous),
            decoded_only=hits(facts),
            projections=[
                dict(id=e["id"], before=o.get("error"), after=e["error"], source=e["error_source"])
                for o, e in zip(previous, facts, strict=True)
                if e["status"] == "refused"
            ],
        )
    save(OUT / "blind-packets.json", packets)
    save(OUT / "predictions.json", preds)


def configured(fn):
    return clone_function(
        fn,
        {
            **vars(first),
            "ART": OUT,
            "PLAN": PLAN,
            "GEN": DATA,
            "VERSION": V,
            "freeze": freeze,
            "capture": capture,
        },
    )


def summary():
    configured(first.evaluate)()
    sealed = read(OUT / "predictions.json")
    original = read(first.PLAN)
    follow = read(second.PLAN)
    current = read(PLAN)
    groups = {}
    detail = []
    cash = account()
    for base, items, group, previously_reviewed in (
        (first.ART, original["historical"], "history", True),
        (first.ART, original["fresh"], "first_blind", True),
        (second.OUT, follow["fresh"], "second_blind", True),
        (OUT, current["fresh"], "final_blind", False),
    ):
        if group == "history":
            refs = {
                k: r["label"]
                for s in first.PARTS
                for k, r in read(first.OLD / f"blind-review/final/{s}.json").items()
            }
        else:
            refs = {k: r["label"] for k, r in read(base / "blind-reference.json")["rows"].items()}
        raw_files = {}
        for w in items:
            if w["source"] not in raw_files:
                raw_files[w["source"]] = native_actions(w)
            facts = first.events(w, raw_files[w["source"]], first.projection.public_action)
            r = predict(facts)
            y = refs[w["id"]]
            hits = r["alerts"]
            if group == "final_blind" and r["alerts"] != sealed[w["id"]]["alerts"]:
                raise ValueError("Prediction changed after review")
            link = [
                v
                for v in hits
                if y["finding"] == "CONFIRMED" and set(v["observed"]) & set(y["evidence_ids"])
            ]
            c = groups.setdefault(group + "/" + w["split"], Counter())
            f = y["finding"]
            c[f] += 1
            c["windows"] += 1
            c["detected"] += bool(link)
            c["flagged"] += bool(hits)
            c["normal_flagged"] += bool(hits) and f == "NORMAL"
            c["unknown_flagged"] += bool(hits) and f == "UNKNOWN"
            c["alerts"] += len(hits)
            c["linked"] += len(link)
            c["unknown_alerts"] += len(hits) if f == "UNKNOWN" else 0
            c["awaiting_owner"] += sum(v["status"] == "awaiting_owner" for v in r["transitions"])
            c["observed_self_recovery"] += sum(
                v["status"] == "recovered" and v.get("prior_status") == "awaiting_owner"
                for v in r["transitions"]
            )
            if hits or f == "CONFIRMED" or r["transitions"]:
                detail.append(
                    dict(
                        id=w["id"],
                        panel=group,
                        split=w["split"],
                        task=w["task"],
                        reference=y,
                        linked=[x["id"] for x in link],
                        alerts=hits,
                        transitions=r["transitions"],
                        already_reviewed=previously_reviewed,
                    )
                )
    votes = read(OUT / "blind-reference.json")["rows"]
    bills = [
        read(d / "evaluation.json")["billing"].get("settled", {})
        for d in [first.ART, second.OUT, OUT]
    ]
    total = {k: sum(b.get(k, 0) for b in bills) for k in ("calls", "tokens", "nanoyuan")}
    if cash["paid"] - original["opening_account"]["paid"] != total["nanoyuan"] or cash["pending"]:
        raise ValueError("Cash usage did not reconcile")
    save(
        OUT / "final-audit.json",
        dict(
            groups=groups,
            relevant_windows=detail,
            paid_total=total,
            per_panel_spend=bills,
            closing_cash=cash,
            final_blind_review=dict(
                task_count=len({w["task"] for w in current["fresh"]}),
                repository_count=len({w["repository"] for w in current["fresh"]}),
                paired=sum(bool(v["first"] and v["second"]) for v in votes.values()),
                adjudicated=sum(v["provenance"] == "adjudicated" for v in votes.values()),
                unavailable=sum(v["provenance"] == "unavailable" for v in votes.values()),
            ),
            published_original=digest(first.OLD / "ada/sequence/evaluation.json")
            == original["original_report"],
            formal_task_generations=0,
            reference_material="Separate blind model judgments from before any scoring or detector output. The older 200+64+32 windows are diagnostic for the final version.",
        ),
    )


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        capture(freeze())
    elif sys.argv[1] == "review":
        configured(first.review_fresh)(output=1800)
    elif sys.argv[1] == "evaluate":
        summary()
