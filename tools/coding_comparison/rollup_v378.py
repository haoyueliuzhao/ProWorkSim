"""Offline audit ledger from archived G1 and G2 replies. No model, container or grading."""

from pathlib import Path
from collections import Counter
import csv, json, sys

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
from inputs_v378 import ART, PREV, CACHE, read, r
from source_v377 import OLD


def collect():
    catalog = {t["iid"]: t for t in read(OLD / "catalog.json")["rows"]}
    groups = read(OLD / "cohorts.json")["clusters"]
    rows = []
    versions = Counter()
    for label, dirname, manifest, source in [
        ("G1", "local-v376g1", OLD / "G1.json", PREV / "G1-audit.json"),
        ("G2", "local-v377g2", PREV / "G2.json", ART / "G2-audit.json"),
    ]:
        plan = read(manifest)
        group = {c["stages"][label]: c["cluster"] for c in groups}
        audit = read(source)
        root = r.DATA / "runs" / dirname
        results = read(root / "summary.json")
        assert {(x["task"], x["arm"]) for x in results} == set(map(tuple, plan["jobs"]))
        for x in results:
            task = x["task"]
            arm, seed = x["arm"].split("-")
            term = x["terminal"]
            score = x["score"]
            assert x["correct_delivery"] == (term["finished"] and score["resolved"])
            d = root / "generation" / x["arm"] / task
            metric = Counter()
            for p in d.glob("calls/*/*/response.json"):
                u = read(p)["usage"]
                m = p.parents[1].name
                assert u["total_tokens"] == u["prompt_tokens"] + u["completion_tokens"]
                metric["in"] += u["prompt_tokens"]
                metric["out"] += u["completion_tokens"]
                metric[m] += u["total_tokens"]
                metric["calls"] += 1
                v = read(p.with_name("snapshot.json"))["prompt_version"]
                versions[label, m, v] += 1
            assert (
                term["tokens"]
                == metric["in"] + metric["out"]
                == sum(metric[a] for a in ["A", "B", "C", "D", "OSA"])
            )
            meta = catalog[task]
            item = dict(
                stage=label,
                cluster=group[meta["row"]],
                row=meta["row"],
                repo=meta["repo"],
                iid=task,
                seed=int(seed),
                arm=arm,
                submitted=int(term["finished"]),
                code=int(score["resolved"]),
                correct_delivery=int(x["correct_delivery"]),
                stop=term["termination"],
                empty_patch=int(term["empty_candidate"]),
                requests=metric["calls"],
                input=metric["in"],
                output=metric["out"],
                total=term["tokens"],
                owner=metric["A"],
                peers=metric["B"] + metric["C"] + metric["D"],
                OSA=metric["OSA"],
            )
            rows.append(item)
        for a, v in audit["arms"].items():
            items = [x for x in rows if x["stage"] == label and x["arm"] == a]
            assert len(items) == v["scored"] == 60
            assert sum(x["total"] for x in items) == v.get(
                "terminal_tokens", v.get("closed_or_interrupted_tokens")
            )
            assert sum(x["correct_delivery"] for x in items) == v["correct_delivery"]
            print(
                label,
                a,
                {
                    k: sum(x[k] for x in items)
                    for k in ["input", "output", "owner", "peers", "OSA", "requests"]
                },
                flush=True,
            )
    assert len(rows) == 300
    with (ART / "formal-300.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(
            sorted(rows, key=lambda x: (x["stage"], x["cluster"], x["seed"], x["arm"]))
        )
    print(versions)


if __name__ == "__main__":
    collect()
