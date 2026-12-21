"""Draft only. Deterministic ID exclusions, then paired task-cluster sensitivity. No model."""

import csv
import json
import random
import re
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from statistics import mean
from audit_v353_final import ROOT, RUN, read

SEED = 354120
TRIALS = 3000
OUT = ROOT / "artifacts/local-v355-design"


def selection(old,*,return_unused=False):
    # Superset of v353 exclusions; additionally exclude published panel reserves and failed controls.
    prior = {p.name for p in (RUN / "coding-baselines-25-20261130/generation").glob("*/*/*")}
    prior.update(p.name for p in RUN.glob("local-v*/generation/*/*"))
    prior.update(p.stem for p in (ROOT / "artifacts").glob("*/inputs/*.json"))
    prior.update(old)
    for p in (ROOT / "artifacts").glob("local-v*/panel.json"):
        obj = read(p)
        if isinstance(obj, dict):
            prior.update(
                x["instance_id"]
                for x in obj.get("rows", [])
                if isinstance(x, dict) and "instance_id" in x
            )
    # Exclude the older small SWE panels too, even where previous run folders were retired.
    for pattern in ("panel.json", "*task-design*/plan.json"):
        for path in (ROOT / "artifacts").glob("software-benchmark-v[12]*/**/" + pattern):
            prior.update(re.findall(r"[a-zA-Z0-9_.-]+__[a-zA-Z0-9_.-]+-\d+", path.read_text()))
    ids = {}
    for n in range(0, 6000, 12):
        task = read(RUN / f"software-benchmark-v064/full-verified-r1/configs/{n}.json")[
            "public_task"
        ]
        ids[task["instance_id"]] = n
    assert len(ids) == 500
    unused = set(ids) - prior
    repos = defaultdict(list)
    for name in sorted(unused, key=lambda k: sha256(f"{SEED}/{k}".encode()).digest()):
        repos[name.split("__")[0]].append(name)
    if return_unused:
        return repos,ids
    available = {k: len(v) for k, v in sorted(repos.items())}
    order = sorted(repos)

    def take(n, limit):
        batch = []
        while len(batch) < n:
            candidates = [k for k in order if len(repos[k]) > limit[k]]
            if not candidates:
                raise ValueError("not enough disjoint tasks")
            for k in candidates:
                key = repos[k].pop(0)
                batch.append(dict(instance_id=key, index=ids[key]))
                if len(batch) == n:
                    return batch

    dev = take(12, {k: len(v) // 2 for k, v in repos.items()})
    reserve = take(40, Counter())
    assert len({k["instance_id"] for k in dev + reserve}) == 52
    return dict(
        stage="candidate_only_no_model_no_controls",
        seed=SEED,
        eligible=available,
        historical=sorted(old),
        development=dev,
        reserve=reserve,
    )


@lru_cache(None)
def threshold(counts):
    # Two-sided exact sign flips of a whole task, including its 3 paired repeats.
    dist = Counter({0: 1})
    for step, n in enumerate(counts, 1):
        for _ in range(n):
            d = Counter()
            for v, f in dist.items():
                d[v + step] += f
                d[v - step] += f
            dist = d
    tails = Counter()
    for value, n in dist.items():
        tails[abs(value)] += n
    mass = 0
    for value in sorted(tails, reverse=True):
        mass += tails[value]
        if 20 * mass > sum(dist.values()):
            return value


def simulate(rows):
    data = defaultdict(dict)
    for r in rows:
        key = r["task"], r["seed"]
        data[key][r["group"]] = int(r["delivered"] == "True")
    assert len(data) == 24 and all(len(x) == 4 for x in data.values())
    pairs = defaultdict(list)
    for (task, _), p in sorted(data.items()):
        pairs[task].append(p["G11"] - p["G00"])
    assert len(pairs) == 12 and all(len(v) == 2 for v in pairs.values())
    bank = list(pairs.values())
    rng = random.Random(SEED)
    cost = mean(float(r["seconds"]) for r in rows)
    results = []
    for n in (12, 30, 40):
        for scale in (0, 0.5, 1):
            hits = 0
            for _ in range(TRIALS):
                total = 0
                counts = [0] * 4
                for _ in range(n):
                    a, b = rng.choice(bank)
                    v = 3 * a + (b - a) * rng.getrandbits(3).bit_count()
                    total += v if rng.random() < (1 + scale) / 2 else -v
                    counts[abs(v)] += 1
                hits += abs(total) > threshold(tuple(counts[1:]))
            results.append(
                dict(
                    tasks=n,
                    seeds=3,
                    runs=n * 12,
                    assumed_gap=scale * mean(map(mean, bank)),
                    rejection_fraction=hits / TRIALS,
                    serial_team_hours=n * 12 * cost / 3600,
                )
            )
    return dict(
        seed=SEED,
        simulations_per_cell=TRIALS,
        contrast="G11 minus G00 correct delivery",
        differences=pairs,
        results=results,
    )


if __name__ == "__main__":
    with (ROOT / "artifacts/local-v353-review/final-cells.csv").open() as f:
        rows = list(csv.DictReader(f))
    panel = selection({r["task"] for r in rows})
    sim = simulate(rows)
    OUT.mkdir(exist_ok=True)
    for name, obj in [("panel", panel), ("sensitivity", sim)]:
        (OUT / (name + ".json")).write_text(json.dumps(obj, indent=2) + "\n")
    print(panel["eligible"], sim["differences"])
    for row in sim["results"]:
        print(row)
