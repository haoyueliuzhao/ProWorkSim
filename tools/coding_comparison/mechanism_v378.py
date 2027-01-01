"""Describe realized paths. Grouping after intervention does not identify causal effects."""

from inputs_v378 import ART, CACHE, PREV, r, read, fixed
from collections import Counter, defaultdict
from analysis_v378 import ROOT


def decision_key(events):
    result = next(x for x in events if x["event_type"] == "organization_result")
    before = events[result["source_event"] - 1]
    specs = before.get("arguments", {}).get("assignments", [])
    return dict(
        operation=result.get("operation", result["status"]),
        jobs=[{k: y.get(k) for k in ("job", "input_case", "need")} for y in specs],
    )


def main():
    src = read(ART / "G2-audit.json")
    panel = read(PREV / "panel.json")
    ids = dict(zip(panel["rows"], panel["pro"], strict=True))
    transitions = defaultdict(Counter)
    beginnings = {}
    counts = defaultdict(Counter)
    terms = defaultdict(Counter)
    disagree = []
    for entry in src["rows"]:
        cluster = entry["cluster"]
        for seed in ("37701", "37702"):
            key = cluster + "-" + seed
            fields = entry[seed]
            ops = {}
            for a in ("S", "D0", "D+A"):
                d = ROOT / "generation" / (a + "-" + seed) / ids[cluster]
                terminal = read(d / "terminal.json")
                terms[a][terminal["termination"]] += 1
                counts[a]["empty"] += terminal["empty_candidate"]
                counts[a]["above4.5m"] += terminal["tokens"] >= 4500000
                if a == "S":
                    continue
                ev = read(d / "timeline.json")
                ops[a] = decision_key(ev)
                counts[a]["opening_peers"] += len(ops[a]["jobs"])
                counts[a]["candidate_before_peer"] += int(
                    any(
                        e["event_type"] == "artifact_checkpoint"
                        and e["actor"] == "A"
                        and e["status"] == "created"
                        for e in ev[
                            : next(
                                (
                                    e["event_id"]
                                    for e in ev
                                    if e["event_type"] == "action" and e["actor"] in ("B", "C", "D")
                                ),
                                0,
                            )
                        ]
                    )
                )
            beginnings[key] = ops
            base, exp = fields["D0"], fields["D+A"]
            for f in ("added", "first"):
                a, b = [bool(t[f]) if f == "added" else t[f] for t in (base, exp)]
                group = transitions[f"{f} {a} => {b}"]
                group.update(
                    pairs=1,
                    D0=base["passed"],
                    DA=exp["passed"],
                    token_delta=exp["tokens"] - base["tokens"],
                    DA_wins=int(exp["passed"] > base["passed"]),
                    D0_wins=int(exp["passed"] < base["passed"]),
                )
            if base["passed"] != exp["passed"]:
                disagree.append(key)
    libraries = read(PREV / "libraries.json")["MA"]
    hit = [(card["id"], src["displayed"].get(card["id"], 0)) for card in libraries]
    tops = sorted(hit, key=lambda x: -x[1])
    result = dict(
        groups=transitions,
        terminations=terms,
        counts=counts,
        disagree=disagree,
        most_frequent=tops[:6],
        not_shown=[k for k, n in hit if not n],
        same_opening_including_assignments=sum(d["D0"] == d["D+A"] for d in beginnings.values()),
        opening=beginnings,
    )
    fixed(ART / "mechanism.json", result)
    print(result["same_opening_including_assignments"], terms, counts)


if __name__ == "__main__":
    main()
