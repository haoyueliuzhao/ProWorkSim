"""Task-paired G1 readout. Can report progress; never promotes incomplete pairs."""

import json
from collections import Counter
from native_v376 import ART, RAW, r, read
from intake_v376 import sha


def summarize(root, plan, cohorts):
    cells = []
    pairs = []
    tasks = []
    for c in cohorts["clusters"]:
        i = c["stages"]["G1"]
        iid = RAW[i]["instance_id"]
        votes = []
        for seed in plan["seeds"]:
            duo = {}
            for arm in plan["arms"]:
                key = f"{arm}-{seed}"
                d = root / "generation" / key / iid
                end = d / "terminal.json"
                score = root / "scores" / key / iid / "score.json"
                term = read(end) if end.exists() else None
                parsed = read(score) if score.exists() else {}
                code = parsed.get("resolved")
                if code is not None:
                    assert type(code) is bool and term is not None
                    assert (
                        sha(read(d / "prediction.json")["model_patch"].encode())
                        == parsed["patch_sha256"]
                    )
                interrupted = (d / "interruption.json").is_file()
                tokens = (
                    term["tokens"]
                    if term
                    else read(d / "interruption.json")["tokens"]
                    if interrupted
                    else None
                )
                if tokens is not None:
                    assert tokens <= plan["cap"]
                row = dict(
                    cluster=c["cluster"],
                    row=i,
                    seed=seed,
                    arm=arm,
                    started=d.is_dir(),
                    interrupted=interrupted,
                    submitted=term["finished"] if term else None,
                    code=code,
                    delivery=term["finished"] and code if code is not None else None,
                    tokens=tokens,
                    empty_parser=parsed.get("parsed") == 0,
                )
                if row["empty_parser"]:
                    row["review"] = (
                        "inspect stdout/stderr for compilation or infrastructure failure"
                    )
                cells.append(row)
                duo[arm] = row["delivery"]
            if None not in duo.values():
                diff = int(duo["D0"]) - int(duo["S"])
                votes.append(diff)
                pairs.append(dict(row=i, seed=seed, **duo, difference=diff))
        if len(votes) == len(plan["seeds"]):
            tasks.append(
                dict(
                    cluster=c["cluster"], row=i, difference=sum(votes) / len(votes), per_seed=votes
                )
            )
    arms = {}
    for a in plan["arms"]:
        v = [x for x in cells if x["arm"] == a]
        total = sum(x["delivery"] is True for x in v)
        missing = sum(x["delivery"] is None for x in v)
        arms[a] = dict(
            registered=len(v),
            started=sum(x["started"] for x in v),
            scored=len(v) - missing,
            code=sum(x["code"] is True for x in v),
            submitted=sum(x["submitted"] is True for x in v),
            correct_delivery=total,
            unresolved_or_unstarted=missing,
            delivery_bounds=[total / len(v), (total + missing) / len(v)],
            closed_or_interrupted_tokens=sum(x["tokens"] or 0 for x in v),
        )
    return dict(
        arms=arms,
        complete_tasks=len(tasks),
        wins_by_seed_pair=Counter(
            "both" if x["D0"] and x["S"] else "D0" if x["D0"] else "S" if x["S"] else "neither"
            for x in pairs
        ),
        D0_minus_S=sum(x["difference"] for x in tasks) / len(tasks) if tasks else None,
        requires_review=[
            (x["row"], x["arm"], x["seed"]) for x in cells if x["interrupted"] or x["empty_parser"]
        ],
        tasks=tasks,
        pairs=pairs,
        cells=cells,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            summarize(
                r.DATA / "runs/local-v376g1", read(ART / "G1.json"), read(ART / "cohorts.json")
            ),
            indent=2,
        )
    )
