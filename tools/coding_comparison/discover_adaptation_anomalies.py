"""Mine raw discovery histories, induce source-anchored patterns, then evaluate a frozen detector."""

from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adaptation_campaign import ART, ROOT, digest, identity, jobs, obj, paid, read, save
from freeze_adaptation_windows import HIST
from review_adaptation_windows import reference, enum
from proworksim.software_open_anomalies import compile_pattern, matches, seeds, symbol

DEST = ART / "ada"
REVIEW = ART / "blind-review/final"
S = {"type": "string"}
PATT = obj(
    dict(
        title=S,
        window=S,
        event_ids={"type": "array", "items": S, "minItems": 2, "maxItems": 4},
        relation=enum("any", "same_actor", "different_actors", "same_subject", "same_version"),
        unless=enum("none", "same_subject_later_succeeds"),
        mechanism=S,
        difference_from_A1_A5=S,
        disconfirmation=S,
        organization_condition=S,
        expected_product=S,
        recipient=S,
        response=enum(
            "keep", "scope", "diagnose", "verify", "handoff", "schedule", "release", "add_member"
        ),
    )
)
SCHEMA = obj({"patterns": {"type": "array", "items": PATT, "maxItems": 3}})
ADA = """You are the independent Anomaly Discovery Agent. You observe finished historical prefixes only. You cannot edit code, change organizations, diagnose by hidden grader, or see future events. The five seeds are recurrent same-target repair failure, unavailable prerequisite, concrete integration conflict, verification missing on an identified candidate, and persistent delivery stall. On residual windows seek an empirically distinguishable sequence that these seeds miss. A frequent action alone is not an anomaly. Provide 0 to 3 hypotheses. Derive signals from exactly 2–4 named chronological events (copy one window ID and eN identifiers exactly). Specify why observable, how a competing normal explanation could refute it, when organization might matter and what an alternate member could produce. Select a relation true of all anchors; use any for a plain sequence. Never assert adoption, private visibility or a coding result without a receipt. Concrete new mechanisms outside the seeds are welcome; a genuinely empty result is valid."""
AUDIT = """Independently review one proposed anomaly mechanism against its empirical witness and the five defined seeds. Verify the cited facts and observable distinction. A reworded known failure or merely routine activity is not a new mechanism. Select distinct only if the evidence supports the claimed mechanism, not just the names of actions. Mark insufficient if causality, missing communication or non-adoption was assumed from absent information. You do not select an organization or see downstream results."""
SEEDS = "A1 repeated same-target repair failure; A2 missing upstream artifact; A3 actual integration conflict; A4 missing validation of a specific version; A5 persistent delivery stall."


def freeze_design():
    f = DEST / "protocol.json"
    if f.exists():
        return read(f)
    p = dict(
        window_index=digest(HIST / "index.json"),
        detector=digest(Path(__file__)),
        predicates=digest(ROOT / "src/proworksim/software_open_anomalies.py"),
        ada_prompt=identity(ADA),
        review_prompt=identity(AUDIT),
        seeds=SEEDS,
        mining="Count action/outcome bigrams up to one intervening event across distinct discovery tasks; these counts are prompts, not detections. ADA may propose different 2–4 action/outcome subsequences, relations and counterexamples anchored in an unflagged discovery window. Normalize by executable pattern, not natural-language title.",
        calibration="Retain hypotheses from at least one matched factual anomaly on discovery or revision; reject if revision has more known-normal matches than evidence-overlapping confirmed matches. Independently review distinction from seeds, retain insufficient evidence as hypotheses. Freeze before inspecting holdout labels.",
        metrics="Window coverage: confirmed reference windows with a prediction sharing binding evidence / all confirmed. Candidate precision: same-site confirmed and evidence-overlapping distinct candidate/window occurrences / all emitted occurrences, also report unresolved bounds. New pattern confirmation requires OUTSIDE reference and matching event + independent novelty judgment; count replicated tasks separately. Feasibility requires a versioned, resource-validated legal menu and a warranted response. Response outcomes require linked product, actual adoption and versioned verification.",
    )
    save(f, p)
    return p


def discover():
    freeze_design()
    idx, packets = reference()
    rows = [r for r in idx["windows"] if r["split"] == "discovery"]
    motifs = defaultdict(set)
    uncovered = []
    for r in rows:
        events = packets[r["id"]]["events"]
        for i, e in enumerate(events):
            for y in events[i + 1 : i + 3]:
                motifs[(symbol(e), symbol(y))].add(r["task"])
        if not seeds(events):
            uncovered.append(r["id"])
    frequent = [
        dict(pair=list(k), tasks=len(v))
        for k, v in sorted(motifs.items(), key=lambda item: (-len(item[1]), item[0]))
        if len(v) >= 2
    ]
    ids = sorted(uncovered, key=lambda x: identity(["ada-discovery", x]))
    groups = [ids[i : i + 7] for i in range(0, len(ids), 7)]

    def propose(g):
        wit = {k: packets[k] for k in g}
        ans = paid(
            "ada-induction",
            identity(g)[:18],
            ADA,
            dict(windows=list(wit.values()), frequent_sequences=frequent[:16]),
            SCHEMA,
            output=3500,
        )
        results = []
        for q in ans.get("answer", {}).get("patterns", []):
            try:
                p = compile_pattern(q, wit)
                results.append(dict(key=identity(p)[:16], pattern=p, proposal=q))
            except (ValueError, KeyError, TypeError) as err:
                results.append(dict(rejected=str(err), proposal=q))
        return dict(windows=g, status=ans["status"], items=results)

    raw = jobs(groups, propose)
    save(
        DEST / "discovery.json",
        dict(windows=len(rows), uncovered=len(ids), frequent=frequent, induction=raw),
    )


def fit():
    idx, packets = reference()
    p = freeze_design()
    if p["detector"] != digest(__file__):
        raise ValueError("ADA protocol changed")
    groups = read(DEST / "discovery.json")["induction"]
    rows = {r["id"]: r for r in idx["windows"] if r["split"] in {"discovery", "revision"}}
    labels = {
        k: v["label"]
        for part in ("discovery", "revision")
        for k, v in read(REVIEW / (part + ".json")).items()
    }
    patterns = {}
    for batch in groups:
        for q in batch.get("items", []):
            if "key" not in q:
                continue
            k = q["key"]
            if k not in patterns:
                patterns[k] = {**q, "examples": []}
            patterns[k]["examples"].append(q["proposal"]["window"])

    def audit(item):
        k, row = item
        stats = {}
        source_tasks = set()
        for part in ("discovery", "revision"):
            n = Counter()
            for wid, r in rows.items():
                if r["split"] != part:
                    continue
                hit = matches(row["pattern"], packets[wid]["events"])
                if not hit:
                    continue
                n["matched"] += 1
                truth = labels[wid]
                if truth["finding"] == "CONFIRMED" and set(truth["evidence_ids"]).intersection(
                    e for h in hit for e in h
                ):
                    n["linked_confirmed"] += 1
                    source_tasks.add(r["task"])
                else:
                    n[truth["finding"]] += 1
            stats[part] = dict(n)
        sample = row["proposal"]["window"]
        reply = paid(
            "ada-novelty",
            k,
            AUDIT,
            dict(seeds=SEEDS, hypothesis=row["proposal"], evidence=packets[sample]),
            obj(
                dict(
                    judgment=enum("distinct", "known", "insufficient"),
                    reason=S,
                    event_ids={"type": "array", "items": S},
                )
            ),
            output=1400,
        )
        judgment = reply.get("answer", {})
        present = {e["id"] for e in packets[sample]["events"]}
        valid = bool(judgment.get("event_ids")) and set(judgment.get("event_ids", [])) <= present
        eligible = (
            bool(source_tasks)
            and stats["revision"].get("NORMAL", 0) <= stats["revision"].get("linked_confirmed", 0)
            and valid
            and judgment.get("judgment") == "distinct"
        )
        return dict(
            **row,
            calibration=stats,
            linked_tasks=sorted(source_tasks),
            novelty=judgment,
            admitted=eligible,
        )

    frozen = jobs(sorted(patterns.items()), audit)
    save(
        DEST / "frozen.json",
        dict(
            protocol=digest(DEST / "protocol.json"),
            classifier="five seed rules plus admitted sequence hypotheses",
            hypotheses=frozen,
            eligible=[r["key"] for r in frozen if r.get("admitted")],
            holdout_labels_used=False,
        ),
    )


def predictions(events, frozen):
    baseline = [dict(pattern=k, evidence=ids, type="seed") for k, ids in seeds(events)]
    extra = []
    for row in frozen["hypotheses"]:
        if not row.get("admitted"):
            continue
        hits = matches(row["pattern"], events)
        if hits:
            extra.append(
                dict(
                    pattern=row["key"],
                    evidence=sorted({e for h in hits for e in h}),
                    type="induced",
                )
            )
    return baseline, extra


def evaluate():
    idx, packets = reference()
    frozen = read(DEST / "frozen.json")
    declared = digest(DEST / "frozen.json")
    rows = [r for r in idx["windows"] if r["split"] == "holdout"]
    predicted = {r["id"]: predictions(packets[r["id"]]["events"], frozen) for r in rows}
    save(DEST / "heldout-predictions.json", dict(frozen=declared, predictions=predicted))
    truth = read(REVIEW / "holdout.json")

    def counts(include):
        c = Counter()
        novel = defaultdict(set)
        cases = []
        for r in rows:
            wid = r["id"]
            y = truth[wid]["label"]
            hits = predicted[wid][0] + (predicted[wid][1] if include else [])
            c["reference_" + y["finding"]] += 1
            c["flagged_windows"] += bool(hits)
            matched = []
            new = []
            for h in hits:
                c["candidate_occurrences"] += 1
                intersection = set(h["evidence"]) & set(y["evidence_ids"])
                if y["finding"] == "UNKNOWN":
                    c["occurrences_unknown"] += 1
                if y["finding"] == "CONFIRMED" and intersection:
                    c["occurrences_linked"] += 1
                    matched.append(h["pattern"])
                    if (h["type"] == "seed" and h["pattern"] == y["seed"]) or (
                        h["type"] == "induced" and y["seed"] == "OUTSIDE"
                    ):
                        c["occurrences_class_aligned"] += 1
                        if h["type"] == "induced":
                            novel[h["pattern"]].add(r["task"])
                            new.append(h["pattern"])
            c["confirmed_covered"] += bool(matched)
            c["confirmed_with_novel"] += bool(new)
            cases.append(dict(id=wid, finding=y["finding"], aligned_new=new, linked=matched))
        c = dict(c)
        num = c.get("candidate_occurrences", 0)
        den = c.get("reference_CONFIRMED", 0)
        return dict(
            counts=c,
            coverage=c.get("confirmed_covered", 0) / den if den else None,
            conservative_precision=c.get("occurrences_linked", 0) / num if num else None,
            precision_with_unknown_upper=(
                c.get("occurrences_linked", 0) + c.get("occurrences_unknown", 0)
            )
            / num
            if num
            else None,
            new_window_fraction=c.get("confirmed_with_novel", 0) / den if den else None,
            independently_observed_novel_patterns={k: sorted(v) for k, v in novel.items()},
            cases=cases,
        )

    save(
        DEST / "holdout.json",
        dict(
            frozen=declared,
            reference=digest(REVIEW / "holdout.json"),
            planned=50,
            seed_only=counts(False),
            seed_plus_open=counts(True),
        ),
    )


if __name__ == "__main__":
    {"freeze": freeze_design, "discover": discover, "fit": fit, "evaluate": evaluate}[sys.argv[1]]()
