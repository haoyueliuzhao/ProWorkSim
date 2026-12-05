"""Induce residual patterns on discovery data, select on revision, then score sealed holdout predictions."""

from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import re

sys.path.insert(0, str(Path(__file__).resolve().parent))
import discover_organization_windows_v282 as corp
import organization_learning_v280 as eng
from review_organization_openings_v281 import paid
from organization_learning_v280 import identity, digest, read, save
from proworksim.software_organization_evidence import typed_candidate

OUT = corp.OUT
PARTS = ("discovery", "revision", "holdout")
RELATIONS = ("same_scope", "same_actor", "different_actor")
REVIEW = """Independently review anonymized, time-bounded public records of a two-person software team. Use only the focus and prior context. CONFIRMED requires a concrete and consequential breakdown with one or more cited focus records. A failed command or exploratory read alone is not proof of stalled work. A participant's diagnosis is a claim and a formatted shell output is not a native test verdict. Distinguish engineering and organizational difficulty and whether a reasonable organizational response is warranted. An available native OSA menu is usually unknown in this external corpus. A1 repeated repair failure on a versioned target; A2 unavailable prerequisite; A3 integration conflict; A4 specific product lacks needed validation; A5 continuing delivery stall. OUTSIDE is legitimate for a consequential different mechanism. NORMAL means no demonstrated problem; UNKNOWN when important evidence is ambiguous. Return every window ID once. Cite only IDs from that window; use at least one focus ID for a confirmed finding. Never use outcome files."""
INDUCE = """You are an anomaly-discovery observer, not the organization strategist or a worker. Inspect unexplained public windows from coding trajectories. Propose zero to two falsifiable candidate mechanisms beyond five known seed families (recurrent target failure, missing prerequisite, merge conflict, missing verification, stalled delivery). Identify two real chronological anchors in one window, their tool/outcome tags and scope/actor relation. Record the strongest alternative normal explanation and what would disprove your proposal. Costs, disagreement, a repeated call or one failure alone are insufficient. The candidate cannot grant permissions, order work, or judge its own validity."""


def protocol():
    f = OUT / "evaluation-protocol.json"
    if f.exists():
        frozen = read(f)
        if (
            digest(Path(__file__)) != frozen["implementation"]
            or digest(Path(corp.__file__)) != frozen["corpus"]
        ):
            raise ValueError("Development and confirmation must use the frozen source")
        return frozen
    p = dict(
        panel=digest(OUT / "panel.json"),
        inputs={s: digest(OUT / (s + "-packets.json")) for s in PARTS},
        count=dict(discovery=60, revision=40, holdout=50),
        selection="Induction uses at most 24 residual discovery windows across natural/key/transition strata, including ordinary controls. Model suggestions need exact anchors. Program sequence candidates also reviewed; labels never used for window selection.",
        admission="A candidate needs confirmed OUTSIDE evidence with overlapping cited anchors in at least two different tasks across discovery and revision, including at least one from each. Known-normal matches cannot outnumber confirmed matches on revision. A holdout hit alone does not establish semantic novelty. Results for new patterns require independent confirmation; report nonmatches and unknowns.",
        source_limits="External trajectories preserve command output and timestamped team log, not ProWorkSim private code state, exact native version or permission menu. Do not attribute earlier/later ordering across distinct untimestamped lanes.",
        review=identity(REVIEW),
        induction=identity(INDUCE),
        implementation=digest(Path(__file__)),
        corpus=digest(Path(corp.__file__)),
    )
    save(f, p)
    return p


def reference(part):
    p = protocol()
    if part == "holdout" and not (OUT / "holdout-predictions.json").exists():
        raise ValueError("Seal predictions before reviewing holdout")
    source = OUT / (part + "-packets.json")
    packets = read(source)
    if digest(source) != p["inputs"][part]:
        raise ValueError("Changed blind packet")
    ordered = sorted(packets, key=lambda k: identity(["v282-reference-order", k]))

    def block(keys, role):
        fields = {}
        for k in keys:
            e = packets[k]
            fields[k] = eng.design.object_of(
                finding=eng.design.strings(("CONFIRMED", "NORMAL", "UNKNOWN")),
                family=eng.design.strings(
                    ("A1", "A2", "A3", "A4", "A5", "OUTSIDE", "NONE", "UNKNOWN")
                ),
                layer=eng.design.strings(
                    ("engineering", "organization", "both", "none", "unknown")
                ),
                evidence=eng.design.array(
                    eng.design.strings(x["id"] for x in e["events"]), uniqueItems=True
                ),
                change_warranted=eng.design.strings(("yes", "no", "unknown")),
                reason=eng.design.TEXT,
            )
        result = paid(
            "v282-reference-" + role,
            identity([part, keys])[:18],
            REVIEW,
            {"windows": [packets[k] for k in keys]},
            eng.design.object_of(**fields),
            2200,
        )
        values = {}
        for k in keys:
            v = (result.get("answer") or {}).get(k)
            if v and (
                v["finding"] != "CONFIRMED"
                or (
                    v["family"] not in ("NONE", "UNKNOWN")
                    and (set(v["evidence"]) & set(packets[k]["focus_ids"]))
                )
            ):
                values[k] = v
        return values

    groups = [ordered[i : i + 3] for i in range(0, len(ordered), 3)]
    with ThreadPoolExecutor(8) as pool:
        combined = {
            k: v for a in pool.map(lambda g: block(g, "blind"), groups) for k, v in a.items()
        }
    missing = [k for k in ordered if k not in combined]
    if missing:
        with ThreadPoolExecutor(6) as pool:
            for a in pool.map(lambda k: block([k], "unavailable"), missing):
                combined.update(a)
    rows = {
        k: combined.get(
            k,
            dict(
                finding="UNKNOWN",
                family="UNKNOWN",
                layer="unknown",
                evidence=[],
                change_warranted="unknown",
                reason="No admissible blind vote.",
            ),
        )
        for k in ordered
    }
    save(
        OUT / (part + "-reference.json"),
        dict(
            panel=p["inputs"][part],
            reviewer="Independent DeepSeek context; a single-family reference until separately reviewed",
            rows=rows,
            valid_ballots=len(combined),
            first_pass_missing=missing,
        ),
    )
    return rows


def known(packet):
    result = []
    for e in packet["events"]:
        if e["id"] in packet["focus_ids"] and e["outcome"] == "merge_conflict":
            result.append(
                dict(
                    pattern="A3",
                    observed=[e["id"]],
                    status="candidate",
                    basis="explicit integration conflict output",
                )
            )
        if (
            e["id"] not in packet["focus_ids"]
            or e["outcome"] != "participant_record"
            or not e["scope"]
        ):
            continue
        statement = e.get("statement", "")
        if re.search(
            r"(?i)\b(?:blocked (?:by|on)|cannot (?:proceed|start|continue) until|waiting for (?:you|your|the other|the upstream))\b",
            statement,
        ):
            result.append(
                dict(
                    pattern="A2",
                    observed=[e["id"]],
                    status="candidate",
                    basis="a participant explicitly identifies a blocking prerequisite for a named task; actual unavailability requires review",
                )
            )
    # A1 requires an identified stable version. A published terminal summary with no source version is insufficient.
    return result


def induce():
    protocol()
    packets = read(OUT / "discovery-packets.json")
    windows = read(OUT / "panel.json")["windows"]["discovery"]
    ranked = []
    for s in corp.CATEGORIES:
        eligible = [w for w in windows if w["stratum"] == s and not known(packets[w["id"]])]
        ranked.extend(sorted(eligible, key=lambda w: identity(["v282 residual", w["id"]]))[:8])

    def one(group):
        items = {r["id"]: packets[r["id"]] for r in group}
        tags = sorted({t for v in items.values() for e in v["events"] for t in corp.tags(e)})
        fields = eng.design.object_of(
            name=eng.design.TEXT,
            site=eng.design.strings(items),
            anchors=eng.design.array({"type": "string"}, minItems=2, maxItems=2),
            sequence=eng.design.array(eng.design.strings(tags), minItems=2, maxItems=2),
            relation=eng.design.strings(RELATIONS),
            alternative=eng.design.TEXT,
            falsifier=eng.design.TEXT,
            why_distinct=eng.design.TEXT,
        )
        res = paid(
            "v282-ada",
            identity(list(items))[:16],
            INDUCE,
            dict(windows=items, available_tags=tags),
            eng.design.object_of(patterns=eng.design.array(fields, maxItems=2)),
            2000,
        )
        entries = []
        for q in (res.get("answer") or {}).get("patterns", []):
            spec = dict(sequence=q["sequence"], relation=q["relation"], gap=2)
            if q["anchors"] not in corp.matches(spec, items[q["site"]]):
                entries.append(
                    dict(
                        admissible=False,
                        proposal=q,
                        reason="Predicate does not recover the cited chronological pair",
                    )
                )
                continue
            entries.append(
                dict(
                    admissible=True,
                    kind="open_model",
                    predicate=spec,
                    name=q["name"],
                    anchors=q["anchors"],
                    site=q["site"],
                    competing=q["alternative"],
                    falsifier=q["falsifier"],
                    why_distinct=q["why_distinct"],
                )
            )
        return dict(sites=list(items), status=res["status"], entries=entries)

    with ThreadPoolExecutor(6) as pool:
        groups = list(pool.map(one, [ranked[i : i + 4] for i in range(0, len(ranked), 4)]))
    save(OUT / "induction.json", groups)


def fit():
    spec = protocol()
    if (OUT / "rules.json").exists():
        return read(OUT / "rules.json")
    panel = read(OUT / "panel.json")["windows"]
    groups = read(OUT / "induction.json")
    candidates = {}
    audit = []
    for g in groups:
        for e in g["entries"]:
            if e["admissible"]:
                candidates[identity(e["predicate"])[:16]] = e
    for q in read(OUT / "discovery-sequences.json")["shortlist"]:
        pred = {k: q[k] for k in ("sequence", "relation", "gap")}
        candidates.setdefault(
            identity(pred)[:16],
            dict(
                kind="program",
                predicate=pred,
                name=" → ".join(pred["sequence"]),
                competing="Ordinary exploration or productive handoff.",
                falsifier="The next available action closes the obligation or the evidence concerns another target.",
            ),
        )
    for k, e in candidates.items():
        result = {}
        for part in ("discovery", "revision"):
            labels = read(OUT / (part + "-reference.json"))["rows"]
            packets = read(OUT / (part + "-packets.json"))
            hits = []
            bad = []
            unknown = []
            for row in panel[part]:
                wid = row["id"]
                m = corp.matches(e["predicate"], packets[wid])
                v = labels[wid]
                if not m:
                    continue
                if (
                    v["finding"] == "CONFIRMED"
                    and v["family"] == "OUTSIDE"
                    and any(set(ids) & set(v["evidence"]) for ids in m)
                ):
                    hits.append(dict(site=wid, task=row["task"]))
                elif v["finding"] == "NORMAL":
                    bad.append(wid)
                else:
                    unknown.append(wid)
            result[part] = dict(positive=hits, normal=bad, other=unknown)
        d, r = result["discovery"], result["revision"]
        ok = bool(
            d["positive"]
            and r["positive"]
            and len({v["task"] for v in d["positive"] + r["positive"]}) >= 2
            and len(r["normal"]) <= len(r["positive"])
        )
        audit.append(dict(id=k, hypothesis=e, fit=result, provisionally_admitted=ok))
    rules = dict(
        protocol=identity(spec),
        labels_used=["discovery", "revision"],
        candidates=audit,
        admitted=[a for a in audit if a["provisionally_admitted"]],
    )
    save(OUT / "rules.json", rules)
    return rules


def predict():
    rules = fit()
    panel = read(OUT / "panel.json")["windows"]["holdout"]
    packets = read(OUT / "holdout-packets.json")
    rows = {}
    for row in panel:
        p = packets[row["id"]]
        hits = known(p)
        for candidate in rules["admitted"]:
            hypothesis = candidate["hypothesis"]
            for ids in corp.matches(hypothesis["predicate"], p):
                hits.append(
                    dict(
                        pattern=candidate["id"],
                        observed=ids,
                        status="candidate",
                        competing=hypothesis["competing"],
                        falsifier=hypothesis["falsifier"],
                    )
                )
        source = read(corp.RAW / row["source"])
        for hit in hits:
            anchors = []
            for key in hit["observed"]:
                index = int(key.split(":")[1][1:])
                record = source[index] if row["lane"] == "team" else source["messages"][index]
                anchors.append(
                    dict(
                        id=key,
                        step=index,
                        origin=dict(
                            source=row["source"],
                            file_sha256=row["file_sha256"],
                            index=index,
                            original=identity(record),
                        ),
                    )
                )
            evidence = typed_candidate(
                hit["pattern"],
                anchors,
                scope=dict(task=row["task"], lane=row["lane"], version=None),
                alternative=hit.get(
                    "competing",
                    "An ordinary or already resolved work transition can produce similar evidence.",
                ),
                falsifier=hit.get(
                    "falsifier",
                    "The prerequisite or merged state was already available at the cited time.",
                ),
            )
            hit.update(evidence)
        rows[row["id"]] = hits
    save(
        OUT / "holdout-predictions.json",
        dict(
            rules=digest(OUT / "rules.json"),
            packets=digest(OUT / "holdout-packets.json"),
            rows=rows,
        ),
    )


def evaluate():
    frozen = read(OUT / "holdout-predictions.json")
    truth = read(OUT / "holdout-reference.json")["rows"]
    stats = defaultdict(Counter)
    details = []
    for row in read(OUT / "panel.json")["windows"]["holdout"]:
        k = row["id"]
        v = truth[k]
        hits = frozen["rows"][k]
        linked = [
            h
            for h in hits
            if v["finding"] == "CONFIRMED"
            and (
                h["pattern"] == v["family"]
                or (h["pattern"] not in {"A1", "A2", "A3", "A4", "A5"} and v["family"] == "OUTSIDE")
            )
            and set(h["observed"]) & set(v["evidence"])
        ]
        for s in ("all", row["stratum"]):
            stats[s].update(
                windows=1,
                confirmed=v["finding"] == "CONFIRMED",
                normal=v["finding"] == "NORMAL",
                unknown=v["finding"] == "UNKNOWN",
                alerted=bool(hits),
                announcements=len(hits),
                matched=len(linked),
                detected=bool(linked),
                false_on_normal=bool(hits) and v["finding"] == "NORMAL",
                outside_labeled=(v["family"] == "OUTSIDE" and v["finding"] == "CONFIRMED"),
                warranted=v["finding"] == "CONFIRMED" and v["change_warranted"] == "yes",
            )
        details.append(dict(site=k, task=row["task"], sample=row["stratum"], label=v, hits=linked))
    result = dict(
        counts=stats,
        rows=details,
        external_native_menu=None,
        causal_interventions=None,
        semantics="Primary blind reference. Additional cross-family or human review required to certify any newly admitted mechanism. Normal comparisons use normal windows only.",
        proposed_rules=len(read(OUT / "rules.json")["candidates"]),
        provisionally_admitted=len(read(OUT / "rules.json")["admitted"]),
    )
    save(OUT / "results.json", result)


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        protocol()
    elif sys.argv[1:] == ["development"]:
        protocol()
        induce()
        reference("discovery")
        reference("revision")
        predict()
    elif sys.argv[1:] == ["confirm"]:
        if not (OUT / "holdout-predictions.json").is_file():
            raise ValueError("No frozen predictions")
        reference("holdout")
        evaluate()
