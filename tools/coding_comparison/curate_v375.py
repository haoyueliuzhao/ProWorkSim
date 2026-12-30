"""Render only finished pairs. Independently reviewed lines remain quarantined until joint conflict review."""

import sys, re
from pathlib import Path
from collections import Counter

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from curate_v372 import fixed, store, SCOPES, SCORES, digest
from offline_v375 import ART, PROMPT, r

BLIND = ART / "blind"


def collect():
    BLIND.mkdir(exist_ok=True)
    spec = r.read(ART / "paired.json")
    assert len(spec["jobs"]) == len(set(map(tuple, spec["jobs"]))) == 60
    all_rows = {}
    for i in range(1, 31):
        key = f"T{i:02d}"
        paths = [
            r.DATA / f"runs/local-v375e/generation/{a}/{key}/summary.json" for a in ["E0", "E1"]
        ]
        if not all(p.exists() for p in paths):
            continue
        raw = r.read(ART / f"packets/{key}.json")
        candidates = []
        for tag, path in zip(("E0", "E1"), paths):
            row = r.read(path)
            label = digest([row["request"], key])[:12]
            card = row.get("card")
            if label in all_rows:
                raise ValueError("label collision")
            valid = row["finish"] == "stop" and store.candidate(raw, card)
            all_rows[label] = dict(
                key=key, policy=tag, **row, valid=valid, binding=digest([raw, card])
            )
            if valid:
                candidates.append(dict(id=label, card=card))
        fixed(
            BLIND / f"{key}.json",
            dict(events=raw["events"], candidates=sorted(candidates, key=lambda v: v["id"])),
        )
    if len(all_rows) == 60:
        fixed(ART / "proposals.json", all_rows)
    print(
        "complete pairs",
        len(all_rows) // 2,
        "reviewable",
        sum(x["valid"] for x in all_rows.values()),
        sorted(p.stem for p in BLIND.glob("T*.json")),
    )


    return all_rows

def checkpoint():
    """No treatment table until all valid candidates have independent reviews."""
    batch = collect()
    forms = {}
    for path in sorted(BLIND.glob("review-*.json")):
        entries = r.read(path)
        assert forms.keys().isdisjoint(entries)
        forms.update(entries)
    assert all(batch[k]["valid"] for k in forms)
    total = Counter()
    for k, v in forms.items():
        assert type(v["factual"]) is bool and v["rationale"].strip()
        assert all(type(v[x]) is int and v[x] in (0, 1, 2) for x in SCORES)
        total["reviewed"] += 1
        total["factual"] += v["factual"]
        for col in SCORES:
            total["zero_" + col] += int(v[col] == 0)
        if v["factual"] and all(v[x] > 0 for x in SCORES):
            assert v["condition"] in SCOPES[batch[k]["card"]["trigger"]]
            total["qualified"] += 1
    print(total)
    return total


def finalize():
    src = r.read(ART / "proposals.json")
    reviews = {}
    for path in sorted(BLIND.glob("review-*.json")):
        forms = r.read(path)
        assert reviews.keys().isdisjoint(forms)
        reviews.update(forms)
    assert set(reviews) == {k for k, x in src.items() if x["valid"]} and len(src) == 60
    for tag in ["E0", "E1"]:
        versions = []
        sources = {}
        status = {}
        metrics = Counter()
        similar = {}
        for label, rec in src.items():
            if rec["policy"] != tag:
                continue
            key = rec["key"]
            card = rec["card"]
            packet = r.read(ART / f"packets/{key}.json")
            assert rec["binding"] == digest([packet, card])
            metrics["attempted"] += 1
            metrics["tokens"] += rec["usage"]["total_tokens"]
            st = status[label] = dict(
                version=1, source=key, binding=rec["binding"], history=["draft"], uses=[]
            )
            if not rec["valid"]:
                st["history"].append("rejected")
                continue
            assert dict(id=label, card=card) in r.read(BLIND / f"{key}.json")["candidates"]
            review = reviews[label]
            st["history"].append("quarantined")
            assert type(review["factual"]) is bool and review["rationale"].strip()
            assert all(type(review[k]) is int and review[k] in (0, 1, 2) for k in SCORES)
            metrics["factual"] += review["factual"]
            if not review["factual"] or not all(review[k] for k in SCORES):
                st["history"].append("rejected")
                continue
            assert review["condition"] in SCOPES[card["trigger"]]
            st["history"].append("validated")
            metrics["qualified"] += 1
            uid = (
                "L"
                + digest([re.sub(r"\W+", " ", card[k].lower()).strip() for k in store.FIELDS])[:12]
            )
            st["id"] = uid
            if any(x["id"] == uid for x in versions):
                metrics["duplicate"] += 1
                st["history"].append("deprecated")
                continue
            sources[key] = dict(packet=packet, card=card)
            similar.setdefault(card["trigger"] + "/" + review["condition"], []).append(uid)
            versions.append(dict(op="add", id=uid, packet=key, binding=rec["binding"], **review))
        prompt = PROMPT if tag == "E0" else PROMPT + "\n" + (ART / "E1.txt").read_text()
        book = store.freeze("G2-G3", tag, digest(prompt), sources, versions)
        assert metrics["attempted"] == 30
        fixed(
            ART / (tag + "-reviewed.json"),
            dict(
                metrics=metrics,
                ledger=status,
                revisions=versions,
                book=book,
                check_overlaps={k: v for k, v in similar.items() if len(v) > 1},
                eligible_for_online=False,
            ),
        )


if __name__ == "__main__":
    {"collect": collect, "checkpoint": checkpoint, "finalize": finalize}[sys.argv[1]]()
