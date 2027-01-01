"""Predict without relevance labels. The historical controller sees its own display history."""

from inputs_v379 import ART, CACHE, PREV, read, fixed, digest
from windows_v379 import windows
from proworksim_coding import advice
from proworksim_coding.transfer_r2 import Ranker, StaticVectors, eligible
from collections import defaultdict, Counter
from pathlib import Path
import sys

# Manually transcribed necessary (not sufficient) conditions for the frozen MA library.
RULES = """FOCUS_OWNER candidate repeated
REVISE_ASSIGNMENT peers candidate active_return
ROUTE peers routable candidate
KEEP has_report
KEEP candidate owner_active
ROUTE peers routable fresh_draft
KEEP candidate owner_active current_check
KEEP adopted peers
ROUTE peers candidate routable owner_changed
KEEP has_report
FOCUS_OWNER candidate has_report
ROUTE conflict peers routable
FOCUS_OWNER solo repeated
PAUSE peers candidate
KEEP candidate owner_active
KEEP candidate peers
KEEP candidate current_check
FOCUS_OWNER peers candidate
ROUTE peers owner_changed has_report routable
ROUTE peers candidate routable
KEEP closing has_report candidate
REVISE_ASSIGNMENT peers has_report candidate
ROUTE closing peers repeated routable
FOCUS_OWNER candidate owner_changed
KEEP peers candidate
KEEP has_report multiple_peers
END peers fresh_draft blocked
KEEP candidate has_report
FOCUS_OWNER adopted blocked
KEEP has_report completion
ROUTE peers candidate owner_changed routable
KEEP peers has_report owner_active
KEEP peers candidate closing owner_changed
REVISE_ASSIGNMENT peers independent_scopes
KEEP multiple_peers independent_scopes
KEEP peers candidate
FOCUS_OWNER fresh_draft candidate
KEEP owner_active candidate
ADD_MEMBER independent_scopes opening
FOCUS_OWNER candidate active_return owner_changed
ROUTE closing peers candidate routable
REVISE_ASSIGNMENT repeated peers active_return no_current_check
END peers completion
ADD_MEMBER opening independent_scopes
ADD_MEMBER opening independent_scopes multiple_requirements
FOCUS_OWNER unreturned repeated
KEEP peers owner_active candidate current_check
ROUTE peers routable
REVISE_ASSIGNMENT peers independent_scopes
KEEP completion multiple_peers has_report
REVISE_ASSIGNMENT peers fresh_draft pending_recheck""".splitlines()


def bind(cards, rules):
    return [
        dict(c, operation=rule.split()[0], requires=rule.split()[1:])
        for c, rule in zip(cards, rules, strict=True)
    ]


def replay():
    base = read(PREV / "libraries.json")["MA"]
    cards = bind(base, RULES)
    fixed(
        ART / "library-guards.json",
        dict(library=digest(base), rules={x["id"]: r for x, r in zip(cards, RULES)}),
    )
    probe = bind(
        read(ART.parent / "local-v378/trigger-check.json")["cards"],
        [
            "KEEP peers active_return awaiting_peer has_time",
            "REVISE_ASSIGNMENT peers conflict blocked",
            "ADD_MEMBER opening independent_scopes has_time",
        ],
    )
    vec = StaticVectors("/data1/proworksim-zhuxinrui/local318/Q")
    engines = dict(lexical=Ranker(cards), hybrid=Ranker(cards, vec), probe=Ranker(probe))
    history = defaultdict(list)
    panel = read(CACHE / "queries.json")
    idmap = {(x["arm"], x["iid"], x["window"]): q for q, x in panel.items()}
    index = {x["id"]: i for i, x in enumerate(base)}
    rows = {}
    stats = defaultdict(Counter)
    # windows uses chronological order within each original trace.
    for v in windows(retrieval=True).values():
        arm, i, n, s = v["arm"], v["iid"], v["window"], v["state"]
        key = (arm, i, n)
        if key in idmap:
            old = panel[idmap[key]]["state"]
            assert (
                set(s["facts"]) - set(old["facts"]) <= {"independent_scopes"}
                and dict(s, facts=old["facts"]) == old
            )
        pred = {}
        for mode in ["legacy", *engines]:
            h = history[mode, arm, i]
            if mode == "legacy":
                selected, meta = advice.transfer(
                    base, [dict(kind=k, event=n) for k in s["triggers"]], h
                )
                chosen = [x["id"] for x in selected]
                seen = {k for e in h for k in e["experience_ids"]}
                tail = [
                    x["id"]
                    for k in s["triggers"]
                    for x in sorted(
                        base, key=lambda c: advice.digest([c["action"], c["expected"], c["unless"]])
                    )
                    if x["trigger"] == k and x["id"] not in seen and x["id"] not in chosen
                ]
                top = (chosen + tail)[:3]
            else:
                selected, meta = engines[mode].retrieve(s, h)
                chosen = [x["id"] for x in selected]
                top = meta["matched_ids"][:3]
            h.append(dict(experience_ids=chosen, advice_keys=meta.get("advice_keys", [])))
            stats[mode].update(chosen)
            if mode != "probe":
                pred[mode] = dict(
                    top=[index[k] for k in top],
                    display=[index[k] for k in chosen],
                    guard_violations=sum(not eligible(cards[index[k]], s) for k in chosen),
                )
        if key in idmap:
            rows[idmap[key]] = pred
    assert len(rows) == 100
    fixed(
        ART / "predictions.json",
        dict(predictions=rows, counts={k: dict(v) for k, v in stats.items()}),
    )
    print([(k, sum(v.values()), len(v)) for k, v in stats.items()], stats["probe"])


if __name__ == "__main__":
    replay()
