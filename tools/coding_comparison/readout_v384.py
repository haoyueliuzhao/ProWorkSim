"""Parse actual OSA decisions and check overlap and cache controls against service receipts."""

from collections import Counter, defaultdict
from itertools import combinations
import sys, json, csv
from stability_v384 import DATA, ART, PLAN, sha, read
from pairs_v381 import accepted
from intake_v376 import fixed

ROOT = DATA / "local-v384m"


def normalize(op):
    return json.dumps(op, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def score(group):
    assert len(group) == 3
    valid = [x for x in group if x["status"] == "valid"]
    n = len(valid)
    distinct = len({v["decision"] for v in valid})
    return dict(
        all_valid=int(n == 3),
        stable=int(n == 3 and distinct == 1),
        strict=int(n == 3 and len({v["answer"] for v in valid}) == 1),
        valid_pairs=n * (n - 1) // 2,
        matching_pairs=sum(x["decision"] == y["decision"] for x, y in combinations(valid, 2)),
        valid=n,
        distinct=distinct,
    )


def extract():
    plan = read(PLAN)
    rows = []
    for block, waves in plan["blocks"].items():
        for wave in waves:
            group = []
            for x in wave["rows"]:
                d = ROOT / block / x["key"]
                if not (d / "done.json").exists():
                    continue
                meta = read(d / "done.json")
                req = read(d / "sent.json")
                response = read(d / "response.json")
                assert (
                    sha(req) == x["sha"]
                    and meta["request"] == response["id"]
                    and meta["usage"] == response["usage"]
                )
                usage = meta["usage"]
                assert usage["total_tokens"] == usage["prompt_tokens"] + usage["completion_tokens"]
                status, op = accepted(req, response)
                answer = response["choices"][0]["message"]
                # IDs vary per response. Include reason and literal formatting, never log hidden reasoning.
                strict = sha(
                    [
                        answer.get("content"),
                        [v.get("function") for v in answer.get("tool_calls") or []],
                    ]
                )
                group.append(
                    dict(
                        block=block,
                        slot=read(ROOT / block / "slot.json")["slot"],
                        key=x["key"],
                        case=x["source"],
                        mode=wave["mode"],
                        temp=wave["temp"],
                        rep=wave["rep"],
                        isolated=wave["isolated"],
                        target=x["target"] and wave["mode"] != "prime",
                        request=x["sha"],
                        semantic_request=sha({k: v for k, v in req.items() if k != "cache_salt"}),
                        start=meta["start"],
                        end=meta["end"],
                        wall=round(meta["end"] - meta["start"], 3),
                        status=status,
                        operation=op["operation"] if op else None,
                        decision=normalize(op),
                        answer=strict,
                        input=usage["prompt_tokens"],
                        output=usage["completion_tokens"],
                        total=usage["total_tokens"],
                        thinking=(usage.get("completion_tokens_details") or {}).get(
                            "reasoning_tokens"
                        ),
                        cached=(usage.get("prompt_tokens_details") or {}).get("cached_tokens"),
                    )
                )
            for v in group:
                v["overlap"] = sum(
                    max(v["start"], p["start"]) < min(v["end"], p["end"])
                    for p in group
                    if p is not v
                )
            rows.extend(group)
    return rows


def analyze(rows):
    assert len(rows) == 204 and len({x["key"] for x in rows}) == 204
    buckets = defaultdict(list)
    totals = defaultdict(Counter)
    for x in rows:
        role = "target" if x["target"] else "prime" if x["mode"] == "prime" else "background"
        totals[role].update({k: x[k] for k in ("input", "output", "total")})
        totals[role]["calls"] += 1
        if x["target"]:
            name = f"{x['temp']}-" + ("isolated" if x["isolated"] else "shared") + "-" + x["mode"]
            buckets[(name, x["block"])].append(x)
    table = defaultdict(Counter)
    details = {}
    for (name, q), g in sorted(buckets.items()):
        assert len({x["semantic_request"] for x in g}) == 1
        assert {x["rep"] for x in g} == {0, 1, 2}
        s = score(g)
        table[name].update(s)
        table[name].update(
            dict(
                tokens=sum(x["total"] for x in g),
                hits=sum((x["cached"] or 0) > 0 for x in g),
                cache_unreported=sum(x["cached"] is None for x in g),
                overlap_two=sum(x["overlap"] == 2 for x in g),
                overlap_one=sum(x["overlap"] == 1 for x in g),
            )
        )
        details[name + "-" + q] = dict(**s, verbs=[x["operation"] or x["status"] for x in g])
    assert len(details) == 32
    return dict(totals=totals, table=table, details=details)


def run():
    rows = extract()
    print("returned", len(rows), "valid", sum(r["status"] == "valid" for r in rows))
    if len(rows) < 204:
        print(Counter((x["block"] for x in rows)))
        return
    stats = analyze(rows)
    fixed(ART / "results.json", stats)
    with (ART / "calls.csv").open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
    print(json.dumps(stats["table"]))


if __name__ == "__main__":
    run()
