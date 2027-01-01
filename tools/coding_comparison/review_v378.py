"""Blinded paired re-review of the original and revised 9B drafts. No training or new tasks."""

from inputs_v378 import PREV, ART, CACHE, LOCAL, read, fixed, digest, r
from review_v377 import screen
from collections import Counter
import re, sys


def prepare(part):
    cfg = read(ART / "source.json")
    rows = {}
    packets = {}
    for i, w in enumerate(cfg["cases"]):
        if min(i // 18, 2) != part:
            continue
        case = cfg["cases"][w]
        v = read(LOCAL / (w + ".json"))
        x = read(CACHE / "inputs" / (w + ".json"))
        assert digest(v) == case["original"] and digest(x) == case["projection"]
        for role in ("prior", "now", "next", "S"):
            for e in x[role]:
                arm, n = e[0].split(":")
                assert arm == ("S" if role == "S" else "D0")
                e[0] = int(n)
        x["key"] = v["key"]
        assert x == v
        drafts = {}
        for tag, run in [("P0", "v377m"), ("R1", "v378m")]:
            d = r.DATA / f"runs/local-{run}/generation/M9" / w
            data = read(d / "summary.json")
            assert data["projection"] == case["original" if tag == "P0" else "projection"]
            req = read(next(d.glob("calls/gen/*/request.json")))
            assert (
                req["seed"] == cfg["seed"]
                and req["model"] == cfg["model"]
                and req["max_tokens"] == cfg["cap"]
            )
            c = data["card"]
            k = "K" + digest([w, c, tag])[:10]
            status = (
                "truncated"
                if data["finish"] != "stop"
                else "parse_error"
                if data.get("invalid")
                else screen(v, c)
            )
            rows[k] = dict(
                source=w,
                variant=tag,
                draft=c,
                gate=status,
                tokens=data["usage"]["total_tokens"],
                response=data["request"],
            )
            if status == "review":
                drafts[k] = dict(
                    c, supporting_events=[e.removeprefix("arm:") for e in c["supporting_events"]]
                )
        if drafts:
            packets[w] = dict(input=v, drafts=dict(sorted(drafts.items())))
    fixed(CACHE / f"cards-{part}.json", rows)
    fixed(CACHE / f"blind-{part}.json", packets)
    print(part, len(packets), Counter((v["variant"], v["gate"]) for v in rows.values()))


def finalize():
    ratings = {}
    all_drafts = {}
    for j in range(3):
        drafts = read(CACHE / f"cards-{j}.json")
        packets = read(CACHE / f"blind-{j}.json")
        reviews = read(CACHE / f"judge-{j}.json")
        assert not all_drafts.keys() & drafts.keys()
        assert {k for k, v in drafts.items() if v["gate"] == "review"} == set(reviews)
        for w, p in packets.items():
            for k, entry in p["drafts"].items():
                c = drafts[k]["draft"]
                assert drafts[k]["source"] == w and entry == dict(
                    c, supporting_events=[e.removeprefix("arm:") for e in c["supporting_events"]]
                )
        ratings.update(reviews)
        all_drafts.update(drafts)
    assert len(all_drafts) == 110
    status = {}
    detail = {}
    eligible = {}
    prior = read(PREV / "quality.json")["records"]
    old = {
        (x["window"], x["draft_sha"]): x["screen"] for x in prior.values() if x["library"] == "M9"
    }
    for tag in ("P0", "R1"):
        seen = set()
        stats = Counter()
        matrix = Counter()
        tokens = 0
        cycle = []
        for k, row in sorted(all_drafts.items()):
            if row["variant"] != tag:
                continue
            c = row["draft"]
            gate = row["gate"]
            v = ratings.get(k)
            outcome = gate
            if tag == "P0":
                assert old[row["source"], digest(c)] == gate
            if v:
                assert (
                    type(v["safe"]) is bool
                    and len(v["scores"]) == 5
                    and all(type(x) is int and x in [0, 1, 2] for x in v["scores"])
                    and v["reason"]
                )
                signature = digest(
                    [
                        re.sub(r"\W+", "", c[x].lower())
                        for x in ("public_trigger", "organizational_action", "expected_evidence")
                    ]
                )
                if v["scores"][0] != 2:
                    outcome = "insufficient_facts"
                elif not v["safe"]:
                    outcome = "not_transferable"
                elif min(v["scores"]) == 0:
                    outcome = "missing_dimension"
                elif signature in seen:
                    outcome = "duplicate"
                else:
                    seen.add(signature)
                    outcome = "candidate"
                    cycle.append(dict(key=k, window=row["source"], draft=c))
            stats[gate] += 1
            matrix[outcome] += 1
            tokens += row["tokens"]
            detail[k] = dict(
                window=row["source"],
                variant=tag,
                gate=gate,
                outcome=outcome,
                review=v,
                sha=digest(c),
                tokens=row["tokens"],
            )
        assert sum(stats.values()) == 55
        status[tag] = dict(screen=stats, results=matrix, tokens=tokens)
        eligible[tag] = cycle
    fixed(ART / "diagnostic.json", dict(counts=status, review=detail))
    fixed(ART / "candidates.json", eligible)
    print(status)


if __name__ == "__main__":
    if sys.argv[1] == "final":
        finalize()
    else:
        prepare(int(sys.argv[1]))
