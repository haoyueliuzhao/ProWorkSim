"""Predeclared Q/B/A comparison. Scores describe potential value of proposals, never execution."""

import sys
import json
import csv
from collections import Counter, defaultdict
from pairs_v381 import accepted
from policy_v382 import proposals, contrast, signature
from writer_v383 import ROOT, ART, CACHE, read, fixed, unpack
from scope_v382 import mask, report
from retrieve_v379 import RULES

ARMS = "BAQ"


def readout(plan, need, done=None):
    out = {}
    for key, c in plan["calls"].items():
        if c["kind"] != "OSA" or (done is not None and key not in done):
            continue
        state, req, res, usage = unpack(key, c)
        status, op = accepted(req, res)
        new = proposals(op, state)
        q = c["case"]
        ids = plan["panel"][q]["ids"]
        verb = op["operation"] if op else None
        out[key] = dict(
            case=q,
            arm=c["arm"],
            seed=c["seed"],
            repeat=c["repeat"],
            scenario=c["group"],
            stratum="exposed" if ids else "same_input",
            need=need[q]["need"],
            status=status,
            valid=int(status == "valid"),
            operation=verb,
            proposal=op,
            new_scope=int(bool(new)),
            scope_keys=[list(x) for x in new],
            matches_hint=int(verb in [RULES[i].split()[0] for i in ids]),
            **usage,
        )
    return out


def freeze():
    plan = read(ART / "plan.json")
    rows = readout(plan, read(ART / "need.json"))
    assert len(rows) == 204
    controls = {}
    for q, v in plan["panel"].items():
        for seed in "12":
            trio = [rows[q + seed + a] for a in ARMS]
            assert len({x["request"] for x in trio}) == (3 if v["ids"] else 1)
            if not v["ids"]:
                controls[q + seed] = dict(
                    distinct=len(set(map(signature, trio))),
                    mixed_scope=len({t["new_scope"] for t in trio}) > 1,
                )
    assert len(controls) == 8
    fixed(ART / "actions.json", rows)
    fixed(ART / "controls.json", controls)
    mask(art=ART, cache=CACHE, version=383)


def analyze(rows, review):
    results = defaultdict(lambda: defaultdict(Counter))
    assessed = {}
    buckets = defaultdict(set)
    for key, row in rows.items():
        arm = row["arm"]
        uid = review["cases"].get(key)
        assert bool(uid) == bool(row["new_scope"])
        label = "none"
        if uid:
            a, b = [review[t][uid]["fit"] for t in "ab"]
            label = a if a == b else "disagree"
        q = row["case"]
        assessed[key] = dict(row, new_scope=int(label == "yes"))
        names = (
            ["control"]
            if row["stratum"] == "same_input"
            else ["main", row["scenario"], "need_" + row["need"], "seed" + str(row["repeat"])]
        )
        for name in names:
            buckets[name].add(q)
            c = results[name][arm]
            c["calls"] += 1
            c["valid"] += row["valid"]
            c["new"] += row["new_scope"]
            c["verb_match"] += row["matches_hint"]
            c[label] += 1
            c[row["operation"] or row["status"]] += 1
            c["tokens"] += row["total"]
    qs = sorted(buckets["main"])
    paired = {}
    for pair in ("QB", "QA", "AB"):
        paired[pair] = {
            kind: contrast(qs, data, *pair)
            for kind, data in [("positive", assessed), ("new", rows)]
        }
    stable = {}
    for arm in ARMS:
        stable[arm] = dict(
            Counter(str(sum(assessed[q + s + arm]["new_scope"] for s in "12")) for q in qs)
        )
    mixed = sum(
        len({assessed[q + s + a]["new_scope"] for a in ARMS}) > 1
        for q in buckets["control"]
        for s in "12"
    )
    return dict(tables=results, paired=paired, positive_seeds=stable, mixed_fit_controls=mixed)


def summarize():
    report(art=ART, cache=CACHE)
    rows = read(ART / "actions.json")
    stats = analyze(rows, read(ART / "scope.json"))
    fixed(ART / "policy.json", stats)
    print(stats["positive_seeds"])
    print(stats["paired"]["QB"])


def usage():
    plan = read(ART / "plan.json")["calls"]
    writers = {x["key"]: x for x in read(ART / "writer.json")["records"].values()}
    rows = read(ART / "actions.json")
    events = list(map(json.loads, (ROOT.parent / "progress.jsonl").read_text().splitlines()))
    sent = [x for x in events if x["event"] == "generate"]
    slots = {x["task"]: x["slot"] for x in sent}
    completed = [x["task"] for x in events if x["event"] == "generate_end" and x["rc"] == 0]
    assert len(plan) == len(sent) == len(completed) and set(plan) == set(slots) == set(
        completed
    ) == set(rows) | set(writers)
    records = []
    totals = defaultdict(Counter)
    for key, c in plan.items():
        row = writers[key] if key in writers else rows[key]
        info = row.get("usage", row)
        usage = {k: info[k] for k in ("input", "output", "thinking", "cached", "total")}
        totals[c["arm"]].update(usage)
        totals[c["arm"]]["calls"] += 1
        records.append(
            dict(
                key=key,
                stage=c["kind"],
                case=c["case"],
                arm=c["arm"],
                seed=c["seed"],
                slot=slots[key],
                gate=row.get("gate", row.get("status")),
                lesson_pass=row.get("accepted"),
                operation=row.get("operation"),
                new_scope=row.get("new_scope"),
                **usage,
                request=info["request"],
            )
        )
    fixed(ART / "cost.json", dict(totals))
    with (ART / "calls.csv").open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(records)
    print(dict(totals))


if __name__ == "__main__":
    {"mask": freeze, "report": summarize, "usage": usage}[sys.argv[1]]()
