"""Import independently masked ballots and retain disagreement, unavailable evidence and custody."""

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from jsonschema import Draft202012Validator
import review_organization_openings_v281 as opening
import recover_anomaly_ballots_v282 as anomaly
from organization_learning_v280 import digest, identity, read, save


def import_rows(paths, expected):
    records = {}
    for path in paths:
        part = read(path)
        if set(part) & records.keys() or not set(part) <= expected:
            raise ValueError("Unexpected or duplicated blind site")
        records.update(part)
    if set(records) != expected:
        raise ValueError("At least one assigned blind site is missing")
    return records


def openings(paths):
    packet = opening.prepare()
    rows = import_rows(paths, set(packet))
    validator = Draft202012Validator(opening.rubric())
    for v in rows.values():
        validator.validate(v)
    save(opening.DEST / "independent.json", rows)
    save(opening.DEST / "released-mapping.json", read(opening.trial.RUN / "blind-mapping.json"))
    save(
        opening.DEST / "independent-custody.json",
        dict(
            reviewers="Two clean-session Codex reviewers, each assigned 10 complete sites. One Codex vote per plan; each is independently compared to the DeepSeek vote.",
            masking="Masked p/q/r/s order per task; only identical packets and rubric. Native compilation status supplied to both reviewers. No arm identity, card, prior grade or future result.",
            inputs=digest(opening.DEST / "packets.json"),
            ballots=[dict(hash=digest(p), sites=sorted(read(p))) for p in paths],
            vote_hash=identity(rows),
        ),
    )
    opening.result()
    a = read(opening.DEST / "deepseek-final.json")
    dimensions = Counter()
    total = Counter()
    for k in rows:
        for lab in opening.LABELS:
            x = a[k]["ratings"][lab]
            y = rows[k]["ratings"][lab]
            for dim, m in x["scores"].items():
                n = y["scores"][dim]
                if min(m, n) < 0:
                    continue
                dimensions[dim] += abs(m - n)
                total[dim] += 1
    save(
        opening.DEST / "cross-family.json",
        dict(
            plans=4 * len(rows),
            pairwise_comparable=total,
            absolute_difference_sums=dimensions,
            equal_fault_sets=sum(
                set(a[k]["ratings"][lab]["faults"]) == set(rows[k]["ratings"][lab]["faults"])
                for k in rows
                for lab in opening.LABELS
            ),
        ),
    )


def windows(paths):
    out = anomaly.trial.OUT
    packets = read(out / "holdout-packets.json")
    votes = import_rows(paths, set(packets))
    valid = {k: anomaly.valid(v, packets[k]) for k, v in votes.items()}
    if not all(valid.values()):
        raise ValueError("Unbound blind ballots: " + str([k for k, v in valid.items() if not v]))
    save(out / "holdout-independent.json", votes)
    ref = read(anomaly.OUT / "holdout.json")["rows"]
    pred = read(out / "holdout-predictions.json")["rows"]
    detail = []
    conf = Counter()
    for r in read(out / "panel.json")["windows"]["holdout"]:
        k = r["id"]
        x = ref[k]
        y = votes[k]
        pair = (x["finding"], y["finding"])
        conf[pair] += 1
        overlap = bool(set(x["evidence"]) & set(y["evidence"]) & set(packets[k]["focus_ids"]))
        confirmed = pair == ("CONFIRMED", "CONFIRMED") and x["family"] == y["family"] and overlap
        detail.append(
            dict(
                id=k,
                task=r["task"],
                stratum=r["stratum"],
                deepseek=x["finding"],
                codex=y["finding"],
                deepseek_family=x["family"],
                codex_family=y["family"],
                same_evidence=overlap,
                both_confirmed=confirmed,
                both_normal=pair == ("NORMAL", "NORMAL"),
                alerts=pred[k],
                coordination_warranted=x["change_warranted"] == "yes"
                and y["change_warranted"] == "yes",
            )
        )
    n = len(votes)
    agreement = sum(val for (a, b), val in conf.items() if a == b) / n
    expected = sum(
        sum(v for (a, _), v in conf.items() if a == kind)
        * sum(v for (_, b), v in conf.items() if b == kind)
        for kind in ("CONFIRMED", "NORMAL", "UNKNOWN")
    ) / (n * n)
    save(
        out / "cross-family.json",
        dict(
            inputs=digest(out / "holdout-packets.json"),
            ballot_sha256=digest(paths[0]),
            reviewer="Separate Codex clean session, masked to predictions and DeepSeek reference",
            matrix={a + "/" + b: v for (a, b), v in conf.items()},
            agreement=agreement,
            cohen_kappa=(agreement - expected) / (1 - expected) if expected < 1 else None,
            concordant_confirmed=sum(v["both_confirmed"] for v in detail),
            concordant_normal=sum(v["both_normal"] for v in detail),
            unresolved=sum(not (v["both_confirmed"] or v["both_normal"]) for v in detail),
            formal_organization_actions=0,
            rows=detail,
        ),
    )


if __name__ == "__main__":
    {"openings": openings, "windows": windows}[sys.argv[1]]([Path(s) for s in sys.argv[2:]])
