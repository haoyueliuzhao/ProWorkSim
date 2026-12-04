"""Cross-repository, outcome-blind holdout measurement of rule, sequence and induced anomaly candidates."""

from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover_adaptation_anomalies as ada
from adaptation_campaign import ART, GEN, ROOT, digest, identity, jobs, obj, paid, read, save
from proworksim.software_open_anomalies import matches, seeds, symbol
from proworksim.software_organization_experience import has_opportunity

OUT = ada.DEST / "sequence"


def freeze():
    path = OUT / "protocol.json"
    if path.exists():
        return
    save(
        path,
        dict(
            design="Supplemental branch registered after initial ADA attributed no independently confirmed novel mechanism, before holdout scoring. Mine ordered pairs within two intervening actions and same/different actor from discovery. Require two discovery tasks, one evidence-linked confirmed discovery site, and a smoothed positive proportion above discovery prevalence. Retain up to 12; require transfer to a separately confirmed revision site, then independently judge actual novelty. A predictive sequence may rediscover a seed.",
            source=digest(Path(__file__)),
            first_detector=digest(ada.DEST / "frozen.json"),
        ),
    )


def calibrate():
    freeze()
    idx, packets = ada.reference()
    roles = {r["id"]: r for r in idx["windows"]}
    labels = {
        k: r["label"]
        for p in ("discovery", "revision")
        for k, r in read(ada.REVIEW / (p + ".json")).items()
    }
    catalog = {}
    hits = defaultdict(lambda: defaultdict(list))
    for k, y in labels.items():
        if roles[k]["split"] != "discovery":
            continue
        es = packets[k]["events"]
        for i, j in combinations(range(len(es)), 2):
            if j - i > 3:
                continue
            e, f = es[i], es[j]
            if "no_tool" in (e["tool"], f["tool"]):
                continue
            pattern = dict(
                sequence=[symbol(e), symbol(f)],
                gap=2,
                relation="same_actor" if e["actor"] == f["actor"] else "different_actors",
                unless="none",
            )
            id_ = identity(pattern)[:16]
            catalog[id_] = pattern
            hits[id_][k].append([e["id"], f["id"]])

    def stats(sites):
        linked = []
        negative = []
        unknown = []
        for k, h in sites.items():
            y = labels[k]
            if y["finding"] == "UNKNOWN":
                unknown.append(k)
            elif y["finding"] == "CONFIRMED" and set(y["evidence_ids"]).intersection(
                t for a in h for t in a
            ):
                linked.append(k)
            else:
                negative.append(k)
        return dict(linked=linked, negative=negative, unknown=unknown)

    known = [
        l
        for k, l in labels.items()
        if roles[k]["split"] == "discovery" and l["finding"] != "UNKNOWN"
    ]
    prior = sum(y["finding"] == "CONFIRMED" for y in known) / len(known) if known else 0
    order = []
    for k, examples in hits.items():
        s = stats(examples)
        p, n = len(s["linked"]), len(s["negative"])
        rate = (p + 1) / (p + n + 2)
        if p and rate > prior and len({roles[x]["task"] for x in examples}) >= 2:
            order.append((-(p * (rate - prior)), -rate, k, s))
    candidates = []
    for _, __, k, s in sorted(order)[:12]:
        pat = catalog[k]
        found = {
            u: h
            for u in labels
            if roles[u]["split"] == "revision" and (h := matches(pat, packets[u]["events"]))
        }
        rev = stats(found)
        candidates.append(
            dict(
                key=k,
                pattern=pat,
                discovery=s,
                revision=rev,
                admitted=bool(rev["linked"]) and len(rev["linked"]) >= len(rev["negative"]),
            )
        )

    def name(c):
        if not c["admitted"]:
            return c
        witnesses = c["discovery"]["linked"][:2] + c["revision"]["linked"][:2]
        x = paid(
            "sequence-mechanism",
            c["key"],
            ada.AUDIT,
            dict(
                seeds=ada.SEEDS,
                pattern=c["pattern"],
                windows=[packets[k] for k in witnesses],
                question="Do the same matched receipts across different tasks establish a distinct observable anomaly mechanism? Name it and its disconfirming condition. Do not infer missing work from absent information.",
            ),
            obj(
                dict(
                    judgment=ada.enum("distinct", "known", "insufficient"),
                    name=ada.S,
                    reason=ada.S,
                    counterexample=ada.S,
                )
            ),
            output=1300,
        )
        return dict(c, mechanism=x.get("answer"))

    save(
        OUT / "frozen.json",
        dict(
            primary=digest(ada.DEST / "frozen.json"),
            training_candidates=len(catalog),
            selected=jobs(candidates, name),
            holdout_used=False,
            implementation=digest(__file__),
        ),
    )


def evaluate():
    if not (OUT / "frozen.json").exists():
        raise ValueError("Freeze the sequential detector before holdout")
    ada.evaluate()
    a = read(ada.DEST / "frozen.json")
    b = read(OUT / "frozen.json")
    idx, packets = ada.reference()
    rows = [r for r in idx["windows"] if r["split"] == "holdout"]
    stock = read(ada.DEST / "heldout-predictions.json")["predictions"]
    combined = {}
    for w in rows:
        k = w["id"]
        cand = {v["pattern"]: v for v in stock[k][0] + stock[k][1]}
        for v in b["selected"]:
            if v.get("admitted") and (ss := matches(v["pattern"], packets[k]["events"])):
                cand[v["key"]] = dict(
                    pattern=v["key"],
                    type="sequence",
                    evidence=sorted({s for hit in ss for s in hit}),
                )
        combined[k] = list(cand.values())
    save(
        OUT / "predictions.json",
        dict(
            primary=digest(ada.DEST / "frozen.json"),
            sequence=digest(OUT / "frozen.json"),
            windows=combined,
        ),
    )
    truth = read(ada.REVIEW / "holdout.json")
    archives = read(ada.HIST / "archives.json")
    histories = read(ada.HIST / "raw-projections.json")["rows"]
    dlinks = {(r["run"], d["step"]): d for r in histories for d in r["decisions"]}
    counts = Counter()
    outside = set()
    supported = set()
    status = []
    feasibility = Counter()
    response = Counter()
    for row in rows:
        k = row["id"]
        y = truth[k]["label"]
        flagged = combined[k]
        matched = []
        counts[y["finding"]] += 1
        for h in flagged:
            counts["proposals"] += 1
            if y["finding"] == "UNKNOWN":
                counts["proposals_unresolved"] += 1
            if y["finding"] == "CONFIRMED" and set(h["evidence"]) & set(y["evidence_ids"]):
                counts["linked_proposals"] += 1
                matched.append(h["pattern"])
                if h["type"] == "seed" and y["seed"] == h["pattern"]:
                    supported.add(h["pattern"])
                v = next((v for v in b["selected"] if v["key"] == h["pattern"]), {})
                nov = (v.get("mechanism") or {}).get("judgment") == "distinct" or h["pattern"] in a[
                    "eligible"
                ]
                if nov and y["seed"] == "OUTSIDE":
                    outside.add(h["pattern"])
                    supported.add(h["pattern"])
        if matched:
            counts["covered_windows"] += 1
        if flagged:
            counts["flagged_windows"] += 1
        f = "not_applicable"
        later = "not_applicable"
        if y["finding"] == "CONFIRMED":
            timeline = read(ROOT / archives[row["run"]]["timeline"])
            snap = timeline["decisions"].get(str(row["last"]))
            f = "unknown_no_exact_menu"
            if y["intervention_warranted"] == "no":
                f = "not_warranted"
            elif y["intervention_warranted"] == "yes" and snap:
                state = read(ROOT / snap["source"])
                valid = [
                    c
                    for c in state["candidates"].values()
                    if c.get("operations") and has_opportunity(state, c)
                ]
                f = "warranted_and_legal_option" if valid else "no_funded_option"
            feasibility[f] += 1
            decision = dlinks.get((row["run"], row["last"]))
            if decision and decision["status"] == "CHANGE":
                ass = decision["assignment"]
                later = (
                    "no_linked_assignment"
                    if ass is None
                    else "formed_adopted_verified"
                    if ass["formed"] and ass["adopted"] and ass["verified"]
                    else "incomplete_evidence_chain"
                )
                response[later] += 1
        status.append(
            dict(
                id=k, finding=y["finding"], matches=matched, intervention=f, observed_response=later
            )
        )
    c = dict(counts)
    den = c.get("CONFIRMED", 0)
    n = c.get("proposals", 0)
    d = sum(response.values())
    save(
        OUT / "evaluation.json",
        dict(
            planned=len(rows),
            counts=c,
            coverage=c.get("covered_windows", 0) / den if den else None,
            precision_lower=c.get("linked_proposals", 0) / n if n else None,
            precision_unknown_upper=(
                c.get("linked_proposals", 0) + c.get("proposals_unresolved", 0)
            )
            / n
            if n
            else None,
            new_patterns=sorted(outside),
            new_fraction_of_class_confirmed_patterns=len(outside) / len(supported)
            if supported
            else None,
            confirmed_pattern_denominator=sorted(supported),
            intervenability=dict(feasibility),
            intervention_verified_lower=feasibility["warranted_and_legal_option"] / den
            if den
            else None,
            response_chain_counts=dict(response),
            historical_response_effective_lower=response["formed_adopted_verified"] / d
            if d
            else None,
            rows=status,
            limit="Feasibility establishes a resource-valid alternative in a warranted window, not its suitability or effect. Response denominator requires an actual CHANGE at the exact window cutoff; missing outcome provenance remains unknown, not code failure.",
        ),
    )


if __name__ == "__main__":
    {"calibrate": calibrate, "evaluate": evaluate}[sys.argv[1]]()
