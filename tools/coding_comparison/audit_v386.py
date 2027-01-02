"""Offline review of v385 only. No vote or label changes and no retrieval mutations."""

from collections import Counter
import hashlib
from observe_v385 import CACHE, ART, RUN, read
from native_v385 import fixed
from review_v385 import accept

OUT = ART.parent / "local-v386"


def quality():
    reviews = read(CACHE / "writer-summary.json")
    ab = [read(CACHE / f"writer-vote-{k}.json") for k in "ab"]
    judge = read(CACHE / "writer-resolution.json")
    blind = read(CACHE / "blind-writer.json")
    rows = {}
    for key, passed in reviews["votes"].items():
        a, b = [x[key] for x in ab]
        assert (accept(a) != accept(b)) == (key in judge)
        assert accept(judge.get(key, a)) == passed
        card = blind[key]["card"]
        rows[key] = dict(
            operation=card["recommended_operation"],
            trigger=card["trigger"],
            votes=[a, b],
            judge=judge.get(key),
            passed=passed,
            lifecycle=["draft", "quarantined", "validated"]
            if passed
            else ["draft", "quarantined", "rejected"],
        )
    fixed(
        OUT / "reviews.json",
        dict(**reviews, detail=rows, accepted=[sum(map(accept, x.values())) for x in ab]),
    )
    print(
        "review",
        len(rows),
        sum(x["passed"] for x in rows.values()),
        Counter((x["operation"], x["passed"]) for x in rows.values()),
    )


def follow():
    panel = read(ART / "pilot.json")
    labels = {}
    for j in range(2):
        data = read(CACHE.parent / f"v386/labels-{j}.json")
        assert not set(labels).intersection(data)
        labels.update(data)
    cards = {
        x["id"]: dict(operation=x["operation"], trigger=x["trigger"], uses=[])
        for x in read(ART / "astra.json")
    }
    detail = {}
    for iid, a in panel["jobs"]:
        arm = a.split("-")[0]
        if arm == "S":
            continue
        k = panel["pro"][iid]["code"] + "-" + arm
        v = read(CACHE / (k + ".json"))
        refs = {x["ref"]: x for x in v["findings"] if x["kind"] == "send"}
        raw = labels.get(hashlib.sha256(k.encode()).hexdigest()[:7], [])
        assert Counter(y for x in raw for y in x["refs"]) == Counter(list(refs)), k
        rows = []
        for item in raw:
            group = [refs[z] for z in item["refs"]]
            observed = [z["presented"] for z in group if z["presented"]]
            applies = [
                a for z in group for a in z["applied"] if z["presented"] and a > z["presented"]
            ]
            if item["confirmed_use"]:
                assert (
                    observed
                    and item["confirmed_use"] in v["owner_actions"]
                    and item["confirmed_use"] > min(observed)
                ), (k, item)
            valid = item["supported"] and item["kind"] in ("new", "corroboration", "contradiction")
            indep = (
                valid
                and item["independent"]
                and any(
                    z["independent_start"] and v["assigned"][z["assignment"]]["complete"]
                    for z in group
                )
            )
            rows.append(
                dict(
                    **item,
                    valid=valid,
                    strict_independent=indep,
                    delivered=bool(observed),
                    applied=applies,
                    assignments=sorted({z["assignment"] for z in group}),
                    verified=False,
                )
            )
            assert not any(z["version_tests"] for z in group)
        e = read(RUN / "generation" / a / iid / "timeline.json")
        decisions = {
            x["source_event"]: x
            for x in e
            if x["event_type"] == "partner_decision" and x["status"] == "accepted"
        }
        for win in e:
            if win["event_type"] != "decision_window" or not win["experience_ids"]:
                continue
            z = decisions.get(win["event_id"], {})
            ws = [key for key, b in v["assigned"].items() if z and b["decision"] == z["event_id"]]
            outcomes = [q for q in rows if q["valid"] and set(q["assignments"]).intersection(ws)]
            for card in win["experience_ids"]:
                c = cards[card]
                c["uses"].append(
                    dict(
                        task=k,
                        window=win["event_id"],
                        triggers=win["kinds"],
                        operation=z.get("operation"),
                        same=z.get("operation") == c["operation"],
                        work=ws,
                        valid_return=len(outcomes),
                        independent_return=sum(q["strict_independent"] for q in outcomes),
                        correct=read(CACHE / "summary.json")[k]["correct"] is True,
                    )
                )
        detail[k] = dict(
            rows=rows,
            investigations=sum(
                z["complete"] and bool(z["inspections"]) for z in v["assigned"].values()
            ),
        )
    for g in ["D0", "D+A"]:
        tasks = [x for k, x in detail.items() if k.endswith("-" + g)]
        zs = [x for a in tasks for x in a["rows"]]
        vs = [x for x in zs if x["valid"]]
        print(
            g,
            Counter(x["kind"] for x in zs),
            sum(a["investigations"] for a in tasks),
            sum(x["strict_independent"] for x in vs),
            len(vs),
            sum(x["delivered"] for x in vs),
            sum(bool(x["applied"] or x["confirmed_use"]) for x in vs),
            sum(bool(x["applied"]) for x in vs),
        )
    for k, c in cards.items():
        us = c["uses"]
        print(
            k,
            len(us),
            sum(z["same"] for z in us),
            sum(bool(z["work"]) for z in us),
            sum(z["independent_return"] for z in us),
        )
    fixed(OUT / "semantic.json", detail)
    fixed(OUT / "advice.json", cards)


if __name__ == "__main__":
    quality()
    follow()
