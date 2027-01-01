"""Public-text shortlist only. Never starts a run, accesses grading material or consumes a reserve."""

from inputs_v379 import PREV, ART, read, fixed
from intake_v376 import TASKS
from proworksim_coding.transfer_r2 import terms
from collections import Counter
from math import log, sqrt


def shortlist():
    old = ART.parent / "local-v376"
    catalog = read(old / "catalog.json")["rows"]
    groups = read(old / "cohorts.json")["clusters"]
    excluded = {n for group in groups for n in group["stages"].values()} | {
        x["row"] for x in catalog if x["previous"]
    }
    for path in (old / "G1.json", PREV / "G2.json"):
        used = read(path)["pro"]
        excluded.update(x["row"] for x in catalog if x["iid"] in used)
    used_issues = {catalog[i]["issue"] for i in excluded}
    used_base = {(catalog[i]["repo"], catalog[i]["base"]) for i in excluded}
    allowed = [
        x["row"]
        for x in catalog
        if x["issue"] not in used_issues and (x["repo"], x["base"]) not in used_base
    ]
    vectors = {}
    freq = Counter()
    # Do not read G3-G5 descriptions for retrieval.
    refs = {k for g in groups for k in (g["stages"]["G1"], g["stages"]["G2"])}
    for i in sorted(refs | set(allowed)):
        v = Counter(terms((TASKS / catalog[i]["iid"] / "instruction.md").read_text()))
        freq.update(v.keys())
        vectors[i] = v
    for i, x in vectors.items():
        v = {k: (1 + log(n)) * log(len(vectors) / freq[k]) for k, n in x.items() if freq[k] > 1}
        norm = sqrt(sum(t * t for t in v.values())) or 1
        vectors[i] = {k: t / norm for k, t in v.items()}

    def cosine(i, j):
        return sum(x * vectors[j].get(k, 0) for k, x in vectors[i].items())

    shortlist = []
    for g in groups:
        i = g["stages"]["G1"]
        j = g["stages"]["G2"]
        picks = sorted(
            [
                (round((cosine(i, k) + cosine(j, k)) / 2, 5), k)
                for k in allowed
                if catalog[k]["lang"] == catalog[i]["lang"]
            ],
            reverse=True,
        )
        shortlist.append(
            dict(
                cluster=g["cluster"],
                mechanism=g["mechanism"],
                contract=g["contract"],
                references=[i, j],
                proposals=[dict(row=k, similarity=v) for v, k in picks[:5]],
            )
        )
    out = dict(
        stage="G2-R preparation only",
        eligible_before_identity_review=len(allowed),
        groups=shortlist,
        review_pending=[
            "mechanism",
            "unique normalized changes",
            "unique tasks",
            "gold pass and empty fail",
        ],
        arms=["S", "D0", "D+A", "D+9"],
        seeds=[37901, 37902],
        team_cap=5000000,
    )
    fixed(ART / "shortlist.json", out)
    print(len(allowed), len({k["proposals"][0]["row"] for k in shortlist}))


if __name__ == "__main__":
    shortlist()
