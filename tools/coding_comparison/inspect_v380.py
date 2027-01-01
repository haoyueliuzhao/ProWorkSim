"""Examine loss by stage; retain the original predictions even when prompt limits matter."""

import json
from collections import Counter
from inputs_v380 import ART, OLD, CACHE, PREV, read, fixed
from inputs_v379 import r
from replay_v380 import key, windows, descriptor, bind, RULES
from proworksim_coding.analogues import rank, can_offer


def main():
    eval_rows = read(ART / "predictions.json")
    refs = read(OLD / "queries.json") | read(OLD / "additional.json")
    annotations = read(OLD / "relevance.json") | read(OLD / "extra-relevance.json")
    rows = {key(v): v["state"] for v in windows(retrieval=True).values()}
    repo = {v["iid"]: v["repo"] for v in eval_rows.values()}
    cards = bind(read(PREV / "libraries.json")["MA"], RULES)
    judged = read(ART / "labels.json")["consensus"]
    cases = read(CACHE / "windows.json")
    output = {}
    counts = Counter()
    supplement = {}
    for q, v in eval_rows.items():
        s = rows[key(v)]
        if len(s["routable"]) == 8:
            base = r.DATA / "runs/local-v377g2/generation" / v["arm"] / v["iid"]
            req = next(
                x["request"]
                for x in read(base / "timeline.json")
                if x["event_type"] == "partner_decision" and x["source_event"] == v["window"]
            )
            raw = next(
                read(f.with_name("request.json"))
                for f in base.glob("calls/OSA/*/response.json")
                if read(f)["id"] == req
            )
            routes = json.loads(raw["messages"][1]["content"])["routable"]
            assert routes[:8] == s["routable"]
            if len(routes) > 8:
                supplement[q] = dict(cases[q], links=routes)
        facts = descriptor(s)[0]
        peers = [
            (
                k,
                descriptor(rows[key(item)]),
                set(annotations[k]["yes"]),
                set(range(51)) - set(annotations[k]["yes"]) - set(annotations[k]["unknown"]),
            )
            for k, item in refs.items()
            if repo[item["iid"]] != v["repo"]
        ]
        pred = v["predictions"]["cases"]
        unblocked = rank(cards, s, peers, [], "cases")
        tags = {}
        for j in judged[q]["yes"]:
            if j in pred["display"]:
                reason = "hit"
            elif j in pred["top"]:
                reason = "display_limit_or_duplicate_action"
            elif not can_offer(cards[j], s, facts):
                reason = "prerequisite_or_stage"
            elif j in unblocked["top"]:
                reason = "repeat_suppression"
            elif not any(j in p[2] for p in peers):
                reason = "no_positive_other_repo"
            else:
                reason = "neighbor_score_or_rank"
            counts[reason] += 1
            tags[str(j)] = reason
        output[q] = tags
    fixed(CACHE / "expanded.json", supplement)
    fixed(
        ART / "misses.json",
        dict(
            counts=dict(counts),
            rows=output,
            expanded={k: len(v["links"]) for k, v in supplement.items()},
        ),
    )
    print(counts, list(supplement))


if __name__ == "__main__":
    main()
