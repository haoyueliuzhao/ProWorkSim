"""One archival judgment per candidate. No parser recovery or filling missing information."""

from collections import Counter
import json
import sys
from panel_v383 import ART, CACHE, RUNS, read, fixed, digest
from writer_v382 import raw, contract, collect, eligible

ROOT = RUNS / "local-v383r/generation"


def unpack(key, meta):
    req, res, usage = raw(key, meta, root=ROOT, cache=CACHE)
    return json.loads(req["messages"][-1]["content"]), req, res, usage


def prepare(batch):
    writer = read(CACHE / "writer.json")
    plan = read(ART / "plan.json")
    packets = {}
    mapping = {}
    for key, meta in plan["calls"].items():
        if meta["kind"] != "writer":
            continue
        w = meta["case"]
        if ("L" if int(w[1:]) <= 12 else "H") != batch:
            continue
        p, _, res, u = unpack(key, meta)
        assert digest(p) == plan["writer"][w]["sha"]
        gate, card = contract(res, p, writer[w]["refs"])
        uid = digest([383, key, res["id"]])[:12]
        mapping[uid] = dict(
            key=key, window=w, arm=meta["arm"], group=meta["group"], gate=gate, usage=u
        )
        if card:
            label = card["observation"]
            packets[uid] = dict(
                before=p["BEFORE"],
                decision=p["DECISION"],
                selected=p["AFTER"][label],
                other_events={k: v for k, v in p["AFTER"].items() if k != label},
                card=card,
            )
    assert len(mapping) == 24
    fixed(CACHE / f"blind-{batch}.json", dict(sorted(packets.items())))
    fixed(CACHE / f"map-{batch}.json", mapping)
    print(batch, len(packets), Counter((x["arm"], x["gate"]) for x in mapping.values()))


def report():
    rows, ties, cards = collect(cache=CACHE, batches="LH")
    verdict = read(CACHE / "resolution.json") if ties else {}
    assert verdict.keys() == ties.keys()
    byarm = {}
    bykey = {}
    for arm in "RS":
        c = Counter()
        contexts = Counter()
        for uid, x in rows.items():
            if x["arm"] != arm:
                continue
            votes = x.get("votes", [])
            if uid in verdict:
                x["resolution"] = verdict[uid]
            passed = votes == [True, True] or (uid in verdict and eligible(verdict[uid]))
            x["accepted"] = passed
            bykey[x["key"]] = x
            c["n"] += 1
            c[x["gate"]] += 1
            c["unanimous"] += votes == [True, True]
            c["dispute"] += uid in verdict
            c["accepted"] += passed
            if votes:
                for i, name in enumerate(["facts", "coverage", "executable", "exception", "novel"]):
                    c[name + "_flag"] += min(r["scores"][i] for r in x["ballots"]) < (
                        2 if i == 0 else 1
                    )
            if passed:
                contexts[cards[uid]["trigger"]] += 1
        byarm[arm] = dict(c, contexts=dict(contexts))
    assert len(bykey) == 48
    pairs = Counter()
    for q in read(CACHE / "writer.json"):
        tag = "".join(a for a in "RS" if bykey[q + a]["accepted"]) or "neither"
        pairs[tag] += 1
    fixed(
        ART / "writer.json",
        dict(summary=byarm, pairs=dict(pairs), records=rows, drafts=cards, activated=[]),
    )
    print(byarm, pairs)


if __name__ == "__main__":
    op = sys.argv[1]
    if op in ("L", "H"):
        prepare(op)
    elif op == "collect":
        collect(cache=CACHE, batches="LH")
    elif op == "report":
        report()
    else:
        raise ValueError(op)
