"""P2 planning only. Public descriptions and sealed exclusion keys, no model or scoring input."""

from intake_v376 import ART, TASKS, read, fixed, CAL
from quality_v381 import PICKS
import re
from collections import Counter
from itertools import combinations


def public(row):
    data = (TASKS / row["iid"] / "instruction.md").read_text()
    text = data.partition("<pr_description>")[2].partition("</pr_description>")[0] or data
    paths = set(
        re.findall(r"(?<![:/\w])(?:[\w.-]+/)+[\w.-]+\.(?:js|py|go|ts|tsx|jsx|yml|json)\b", text)
    )
    identifiers = set(re.findall(r"`([a-zA-Z_][a-zA-Z0-9_.]{5,})\b", text))
    return paths, identifiers


def main():
    rows = read(ART / "catalog.json")["rows"]
    cohorts = read(ART / "cohorts.json")["clusters"]
    used = (
        {x["row"] for x in rows if x["previous"]}
        | {n for c in cohorts for n in c["stages"].values()}
        | set(CAL + PICKS)
    )
    for f in (
        ART / "G1.json",
        ART.parent / "local-v377/G2.json",
        ART.parent / "local-v385/pilot.json",
    ):
        used.update(x["row"] for x in rows if x["iid"] in read(f)["pro"])
    blocked = {(rows[i]["repo"], rows[i][f]) for i in used for f in ("base", "issue")}
    features = {
        x["row"]: public(x)
        for x in rows
        if x["row"] not in used and not any((x["repo"], x[f]) in blocked for f in ("base", "issue"))
    }
    freq = Counter(item for p, n in features.values() for item in n)
    candidates = []
    for a, b in combinations(features, 2):
        x, y = rows[a], rows[b]
        if x["repo"] != y["repo"] or x["issue"] == y["issue"] or x["base"] == y["base"]:
            continue
        p, n = features[a]
        q, m = features[b]
        files = sorted(p & q)
        ids = sorted(
            w
            for w in n & m
            if freq[w] <= 8 and ("." in w or "_" in w or any(v.isupper() for v in w[1:]))
        )
        if not files and not ids:
            continue
        candidates.append(
            dict(rows=[a, b], repo=x["repo"], shared_files=files, common_identifiers=ids)
        )
    selected = []
    seen = set()
    counts = Counter()
    for limit in [1, 2, 3]:
        for x in sorted(
            candidates,
            key=lambda z: (-len(z["shared_files"]), -len(z["common_identifiers"]), z["rows"]),
        ):
            if len(selected) >= 10 or counts[x["repo"]] >= limit:
                continue
            tags = {(x["repo"], rows[i][f]) for i in x["rows"] for f in ("base", "issue")}
            if tags & seen:
                continue
            seen.update(tags)
            counts[x["repo"]] += 1
            selected.append(x)
    # Public-title review rejects near-identical restatements and incidental utility-file matches.
    overrides = {(437, 452): (439, 445), (51, 61): (315, 350), (599, 614): (620, 631)}
    reviewed = {tuple(v["rows"]): v for v in candidates}
    selected = [reviewed[overrides.get(tuple(v["rows"]), tuple(v["rows"]))] for v in selected]
    assert len({(v["repo"], rows[n]["base"]) for v in selected for n in v["rows"]}) == 20
    print(len(features), len(candidates), len(selected), Counter(v["repo"] for v in selected))
    fixed(
        ART.parent / "local-v386/screening.json",
        dict(
            stage="planning only, unordered pairs, no new assignments",
            source="v376/catalog.json",
            excluded=len(used),
            available=len(features),
            pairs=selected,
            title_screen=[dict(excluded=a, replacement=b) for a, b in overrides.items()],
            checks_pending=[
                "semantic relatedness",
                "causal ordering",
                "cross-split duplicate patches",
                "gold and empty",
                "single-agent calibration",
            ],
        ),
    )


if __name__ == "__main__":
    main()
