"""Source-blind quality gate on frozen, independent generation attempts."""

from collections import Counter
import sys
import re

from observe_g2_v371 import ART as OLD, read
from lessons_v371 import r
from proworksim_coding import lesson_store as store
from proworksim_coding.advice import SCOPES
from proworksim_coding.experience import digest

ART = OLD.parent / "local-v372"
BLIND = ART / "blind"
LABELS = ["P0", "PA", "P9"]
SCORES = ["actionable", "scope", "novel", "precision"]


def fixed(path, value):
    if path.exists():
        if read(path) != value:
            raise ValueError(f"Changed sealed file {path}")
    else:
        r.write(path, value)


def collect():
    batch = r.read(ART / "gen.json")
    by_packet = {}
    src = {}
    mapping = {}
    recovery = read(ART / "resume.json") or {"jobs": []}
    for key, tag in batch["jobs"]:
        group = "local-v372j" if [key, tag] in recovery["jobs"] else "local-v372h"
        path = r.pilot.CACHE / group / "generation" / tag / key
        row = read(path / "summary.json")
        if not row:
            continue
        packet = read(ART / "packets" / (key + ".json"))
        label = digest([row["request"], key])[:12]
        card = row.get("card")
        valid = store.candidate(packet, card) and row["finish"] == "stop"
        src[label] = dict(key=key, policy=tag, **row, binding=digest([packet, card]), valid=valid)
        by_packet.setdefault(key, {})
        if valid:
            by_packet[key][label] = card
        mapping.setdefault(key, []).append(label)
    BLIND.mkdir(exist_ok=True)
    for key, labels in mapping.items():
        if len(labels) != 3:
            continue
        pack = read(ART / "packets" / (key + ".json"))
        events = pack["events"]
        entries = []
        for label, card in sorted(by_packet[key].items()):
            entries.append(dict(id=label, card=card))
        # Omit score, cost, model, treatment, names and timing. Same evidence for all versions.
        fixed(BLIND / (key + ".json"), dict(candidates=entries, events=events))
    if len(src) == 90:
        fixed(ART / "proposals.json", src)
    print(len(src), sorted(f.stem for f in BLIND.glob("T*.json")))


def finalize():
    src = read(ART / "proposals.json")
    assert len(src) == 90
    forms = {}
    for file in sorted(BLIND.glob("review-*.json")):
        doc = read(file)
        if set(forms).intersection(doc):
            raise ValueError("two reviews for one candidate")
        forms.update(doc)
    assert set(forms) == {k for k, v in src.items() if v["valid"]}, set(forms) ^ {
        k for k, v in src.items() if v["valid"]
    }
    results = {}
    for tag in LABELS:
        stats = Counter()
        records = {}
        revisions = []
        seen = {}
        for label, rec in src.items():
            if rec["policy"] != tag:
                continue
            stats["total"] += 1
            stats["tokens"] += rec["usage"]["total_tokens"]
            stats["length"] += int(rec["finish"] == "length")
            if not rec["valid"]:
                continue
            stats["valid"] += 1
            form = forms[label]
            key = rec["key"]
            card = rec["card"]
            packet = read(ART / "packets" / (key + ".json"))
            assert rec["binding"] == digest([packet, card])
            assert (
                next(
                    x["card"]
                    for x in read(BLIND / (key + ".json"))["candidates"]
                    if x["id"] == label
                )
                == card
            )
            assert type(form["factual"]) is bool and form["rationale"].strip()
            assert all(type(form[k]) is int and form[k] in (0, 1, 2) for k in SCORES)
            if not form["factual"]:
                continue
            stats["factual"] += 1
            stats.update({k: int(form[k] > 0) for k in SCORES})
            if not all(form[k] for k in SCORES):
                continue
            assert form["condition"] in SCOPES[card["trigger"]], (label, card["trigger"], form)
            stats["qualified"] += 1
            records[key] = dict(card=card, packet=packet)
            normalized = tuple(re.sub(r"\W+", " ", card[k].lower()).strip() for k in store.FIELDS)
            if normalized in seen:
                stats["duplicate"] += 1
                continue
            # Content-based, opaque and identical for identical advice in all arms.
            uid = "L" + digest(normalized)[:12]
            seen[normalized] = uid
            revisions.append(dict(op="add", id=uid, packet=key, binding=rec["binding"], **form))
        assert stats["total"] == 30
        prompt = (ART / "P0.txt").read_text()
        if tag != "P0":
            prompt += "\n" + (ART / f"{tag}.txt").read_text().strip()
        book = store.freeze("G2", tag, digest(prompt), records, revisions)
        stats["active"] = len(book["entries"])
        fixed(ART / (tag + "-revisions.json"), revisions)
        fixed(ART / (tag + "-frozen.json"), book)
        results[tag] = stats
    fixed(ART / "quality.json", results)
    print(results)


def library(tag):
    book = read(ART / (tag + "-frozen.json"))
    revs = read(ART / (tag + "-revisions.json"))
    assert book["author"] == tag and digest(revs) == book["revision"]
    meta = {k["id"]: k for k in revs}
    return [
        dict(item, scope=meta[item["id"]]["condition"], trigger_score=meta[item["id"]]["precision"])
        for item in store.project(book, "G2")
    ]


if __name__ == "__main__":
    {"collect": collect, "finalize": finalize}[sys.argv[1]]()
