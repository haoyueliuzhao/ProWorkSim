"""Review quality and eligibility before enabling any online suggestions."""

from review_v377 import ART, LOCAL, read, fixed, digest, r, screen
from collections import Counter
import json, re


def reusable(k, c):
    return dict(
        id=k,
        trigger=c["public_trigger"],
        action=c["organizational_action"],
        expected=c["expected_evidence"],
        recipient=c["recipient"],
        latest_useful_stage=c["latest_useful_stage"],
        unless=c["unless"],
    )


def qualify():
    d = read(LOCAL / "drafts.json")
    cfg = read(ART / "source.json")
    grades = {}
    for j in range(3):
        results = read(LOCAL / f"judge-{j}.json")
        packets = read(LOCAL / f"blind-{j}.json")
        assert set(results) == {k for x in packets.values() for k in x["drafts"]}
        for w, packet in packets.items():
            assert digest(packet["input"]) == cfg["cases"][w]["projection"]
            for k, shown in packet["drafts"].items():
                row = d[k]
                raw = row["draft"]
                assert row["window"] == w and screen(packet["input"], raw) == "review"
                assert shown == dict(
                    raw,
                    supporting_events=[t.removeprefix("arm:") for t in raw["supporting_events"]],
                )
        assert not grades.keys() & results.keys()
        grades.update(results)
    assert set(grades) == {k for k, v in d.items() if v["status"] == "review"}
    q = {}
    libs = {}
    stats = {}
    for tag in ("MA", "M9"):
        seen = set()
        lib = []
        for k, item in sorted(d.items()):
            if item["library"] != tag:
                continue
            w = item["window"]
            raw = item["draft"]
            status = item["status"]
            v = grades.get(k)
            if v:
                assert (
                    len(v["scores"]) == 5
                    and all(type(x) == int and 0 <= x <= 2 for x in v["scores"])
                    and type(v["safe"]) is bool
                    and v["reason"]
                )
                hint = reusable(k, raw)
                signature = digest(
                    [re.sub(r"\W+", "", hint[x].lower()) for x in ("trigger", "action", "expected")]
                )
                if v["scores"][0] != 2:
                    status = "insufficient_facts"
                elif not v["safe"]:
                    status = "not_transferable"
                elif min(v["scores"]) == 0:
                    status = "missing_dimension"
                elif signature in seen:
                    status = "duplicate"
                else:
                    status = "active"
                    lib.append(hint)
                    seen.add(signature)
            q[k] = dict(
                library=tag,
                window=w,
                source_sha=cfg["cases"][w]["projection"],
                draft_sha=digest(raw),
                screen=item["status"],
                status=status,
                review=v,
            )
        # Record even an empty library. The launcher rejects any selected empty arm.
        libs[tag] = lib
        stats[tag] = dict(
            outcomes=Counter(x["status"] for x in q.values() if x["library"] == tag),
            triggers=Counter(x["trigger"] for x in lib),
        )
    assert len(q) == 110 and {w["window"] for w in q.values()} == set(cfg["cases"])
    print(stats)
    fixed(ART / "quality.json", dict(stats=stats, records=q))
    fixed(ART / "libraries.json", libs)


if __name__ == "__main__":
    qualify()
