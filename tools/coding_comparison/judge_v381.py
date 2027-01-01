"""Blind by candidate, not by origin, with deterministic lineage for every revision."""

import sys
from inputs_v381 import ART, CACHE, read, fixed, digest, r
from confirm_v379 import eligible
from proworksim_coding.lesson_contract import compile_lesson, catalog
from collections import Counter


def prepare(batch):
    src = read(ART / "source.json")
    refs = read(CACHE / "index.json")
    astra = {k: z for p in sorted(CACHE.glob("astra-?.json")) for k, z in read(p).items()}
    assert astra.keys() == src["cases"].keys()
    index = {}
    cards = {}
    view = {}
    root = r.DATA / "runs/local-v381m/generation/M9"
    for w, m in src["cases"].items():
        if (w[0] if w.startswith("W") else ("L" if int(w[1:]) <= 12 else "H")) != batch:
            continue
        p = read(CACHE / f"inputs/{w}.json")
        local = read(root / w / "summary.json")
        assert digest(p) == m["projection"] == local["projection"]
        for arm, out in [("Astra", astra[w]), ("9B", local["card"])]:
            key = "T" + digest([381, arm, w, out])[:10]
            record = dict(arm=arm, window=w, group=m["group"], answer=digest(out))
            if arm == "9B":
                record.update(usage=local["usage"], finish=local["finish"])
            index[key] = record
            try:
                if arm == "9B" and local.get("invalid"):
                    raise ValueError("truncated_or_invalid_json")
                c = compile_lesson(p, refs[w], out)
                if c is None:
                    record["gate"] = "abstain"
                    continue
                record["gate"] = "eligible"
                cards[key] = c
                view[key] = dict(
                    card=c,
                    before=p["BEFORE"],
                    decision=p["DECISION"],
                    selected=p["AFTER"][c["observation"]],
                    other_events={k: v for k, v in p["AFTER"].items() if k != c["observation"]},
                )
            except ValueError as e:
                record["gate"] = str(e).splitlines()[0][:100]
    assert len(index) == (30 if batch == "W" else 24)
    fixed(CACHE / f"blind-{batch}.json", dict(sorted(view.items())))
    fixed(CACHE / f"keys-{batch}.json", index)
    fixed(CACHE / f"cards-{batch}.json", cards)
    print(batch, len(view), Counter((x["arm"], x["gate"]) for x in index.values()))


def collect(batch):
    index = read(CACHE / f"keys-{batch}.json")
    cards = read(CACHE / f"cards-{batch}.json")
    j = [read(CACHE / f"vote-{batch}-{n}.json") for n in "ab"]
    assert j[0].keys() == j[1].keys() == cards.keys()
    for k in cards:
        ballots = [x[k] for x in j]
        votes = list(map(eligible, ballots))
        index[k].update(ballots=ballots, votes=votes)
    return index, cards


def disputes():
    review = {}
    for b in "WLH":
        index, cards = collect(b)
        data = read(CACHE / f"blind-{b}.json")
        for k in cards:
            if len(set(index[k]["votes"])) == 2:
                review[k] = dict(data[k], ballots=index[k]["ballots"])
    fixed(CACHE / "disputes.json", review)
    print(len(review))


def summarize():
    source = read(ART / "source.json")["cases"]
    d = read(CACHE / "disputes.json")
    checks = read(CACHE / "adjudicated.json") if d else {}
    assert checks.keys() == d.keys()
    records = {}
    log = []
    library = {}
    stats = {}
    for b in "WLH":
        index, cards = collect(b)
        for k, c in cards.items():
            row = index[k]
            w = row["window"]
            votes = row["votes"]
            passed = votes == [True, True] or (k in checks and eligible(checks[k]))
            row.update(confirmed=passed, adjudication=checks.get(k))
            common = dict(
                id=k, source=dict(**source[w], refs=c["source"]), card_sha=digest(c), version=1
            )
            log.append(dict(common, state="draft", reason="structured lesson", feedback="review"))
            log.append(
                dict(
                    common, state="quarantined", reason="pending semantic review", feedback="review"
                )
            )
            log.append(
                dict(
                    common,
                    state="validated" if passed else "rejected",
                    reason="independent review " + k,
                    feedback="review",
                    votes=votes,
                    adjudicated=k in checks and passed,
                )
            )
            if passed:
                library[k] = c
        records.update(index)
    assert len(records) == 78
    states = catalog(log)
    assert not any(v["state"] == "active" for v in states.values())
    for group in ["regression", "new"]:
        for arm in ["9B", "Astra"]:
            rows = {
                k: x
                for k, x in records.items()
                if x["arm"] == arm and (x["group"] == "regression") == (group == "regression")
            }
            wins = [k for k in rows if k in library]
            result = dict(
                n=len(rows),
                gates=dict(Counter(x["gate"] for x in rows.values())),
                unanimous=sum(x.get("votes") == [True, True] for x in rows.values()),
                disputes=sum(k in d for k in rows),
                confirmed=len(wins),
                contexts=dict(Counter(library[k]["trigger"] for k in wins)),
                tokens=sum(x.get("usage", {}).get("total_tokens", 0) for x in rows.values())
                if arm == "9B"
                else None,
            )
            stats[group + "_" + arm] = result
            print(group, arm, result)
    fixed(ART / "evaluated.json", dict(results=stats, records=records, cards=library))
    fixed(ART / "revisions.json", log)


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        prepare(sys.argv[2])
    elif sys.argv[1] == "disputes":
        disputes()
    else:
        summarize()
