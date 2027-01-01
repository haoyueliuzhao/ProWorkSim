"""Post-hoc tests, not a new panel. Replay alternatives from the start of each trace."""

from collections import Counter, defaultdict
from replay_v380 import (
    ART,
    CACHE,
    PREV,
    OLD,
    read,
    fixed,
    windows,
    key,
    bind,
    RULES,
    descriptor,
    rank,
)
from eval_v380 import agreement, score

from proworksim_coding.analogues import display_on_change


def main():
    primary = read(ART / "predictions.json")
    orig = read(ART / "labels.json")["consensus"]
    extra = {k: read(CACHE / f"expanded-{k}.json") for k in "ab"}
    assert extra["a"].keys() == extra["b"].keys() == read(CACHE / "expanded.json").keys()
    labels = orig | {k: agreement(extra["a"][k], extra["b"][k]) for k in extra["a"]}
    refs = read(OLD / "queries.json") | read(OLD / "additional.json")
    annotations = read(OLD / "relevance.json") | read(OLD / "extra-relevance.json")
    repo = {v["iid"]: v["repo"] for v in primary.values()}
    tasks = {key(v): q for q, v in primary.items()}
    rows = {key(v): v["state"] for v in windows(retrieval=True).values()}
    cards = bind(read(PREV / "libraries.json")["MA"], RULES)
    pool = {
        name: [
            (
                k,
                descriptor(rows[key(item)]),
                set(annotations[k]["yes"]),
                set(range(51)) - set(annotations[k]["yes"]) - set(annotations[k]["unknown"]),
            )
            for k, item in refs.items()
            if repo[item["iid"]] != name
        ]
        for name in set(repo.values())
    }
    states = defaultdict(set)
    totals = defaultdict(Counter)
    for (i, a, n), s in rows.items():
        free = rank(cards, s, pool[repo[i]], [], "cases")
        fresh = display_on_change(free, s, states[i, a])["display"]
        for name, items in [("unrestricted", free["display"]), ("state_change", fresh)]:
            totals[name]["shown"] += len(items)
            totals[name]["windows_shown"] += bool(items)
        if (i, a, n) in tasks:
            primary[tasks[i, a, n]]["predictions"].update(
                unrestricted=free, state_change=dict(top=free["top"], display=fresh)
            )
    modes = ["legacy", "hybrid", "frequency", "cases", "unrestricted", "state_change"]
    effects = {
        which: {m: score(primary, y, m) for m in modes}
        for which, y in [("original", orig), ("expanded", labels)]
    }
    effects["except_openlibrary"] = {
        m: score(
            {q: x for q, x in primary.items() if x["repo"] != "internetarchive/openlibrary"},
            labels,
            m,
        )
        for m in modes
    }
    fixed(
        ART / "sensitivity.json",
        dict(
            counts={k: dict(v) for k, v in totals.items()},
            review=extra,
            expanded_consensus={k: labels[k] for k in extra["a"]},
            effects=effects,
            additional_predictions={
                k: {m: v["predictions"][m] for m in modes[-2:]} for k, v in primary.items()
            },
        ),
    )
    for tag, summary in effects.items():
        print(
            tag,
            {m: (x["matches"], x["shown"], x["wrong"], x["reference"]) for m, x in summary.items()},
        )
    print(totals)


if __name__ == "__main__":
    main()
