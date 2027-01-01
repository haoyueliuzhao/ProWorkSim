"""Rate one copy of each unique assignment batch. Counts use the original per-call weights."""

from plan_v382 import ART, CACHE, read, fixed, digest
from proworksim_coding.pool import QUESTIONS
from collections import Counter
import sys


def mask(*, art=ART, cache=CACHE, version=382):
    rows = read(art / "actions.json")
    index = read(cache / "need-map.json")
    prior = read(cache / "need.json")
    rev = {q: uid for uid, q in index.items()}
    data = {}
    inv = {}
    for key, x in rows.items():
        if not x["new_scope"]:
            continue
        q = x["case"]
        op = x["proposal"]
        tag = digest([version, rev[q], op])[:11]
        job = data.setdefault(rev[q], dict(before=prior[rev[q]], options={}))
        job["options"][tag] = dict(op=op, claimed_new=x["scope_keys"])
        inv[key] = tag
    fixed(cache / "scope-index.json", inv)
    fixed(
        cache / "scope.json",
        dict(
            questions=dict(QUESTIONS, patch="Produce a proposed repair for A."),
            cases={
                k: dict(before=x["before"], options=dict(sorted(x["options"].items())))
                for k, x in sorted(data.items())
            },
        ),
    )
    print(len(inv), len(set(inv.values())), len(data))


def report(*, art=ART, cache=CACHE):
    rows = read(art / "actions.json")
    idx = read(cache / "scope-index.json")
    a, b = [read(cache / f"scope-{tag}.json") for tag in "ab"]
    assert a.keys() == b.keys() == set(idx.values())
    tags = {}
    for k, v in a.items():
        assert all(x[k]["fit"] in ("yes", "no", "unknown") and x[k]["reason"] for x in (a, b))
        tags[k] = v["fit"] if v["fit"] == b[k]["fit"] else "disagree"
    out = {}
    for k, x in rows.items():
        if x["stratum"] == "same_input":
            continue
        result = tags[idx[k]] if k in idx else "no_new_assignment"
        for name in ["all", x["need"]]:
            c = out.setdefault(name, {}).setdefault(x["arm"], Counter())
            c[result] += 1
            c["n"] += 1
    summary = {tag: {a: dict(c) for a, c in z.items()} for tag, z in out.items()}
    fixed(
        art / "scope.json",
        dict(summary=summary, unique=dict(Counter(tags.values())), cases=idx, a=a, b=b),
    )
    print(Counter(tags.values()), summary["all"])


if __name__ == "__main__":
    {"mask": mask, "report": report}[sys.argv[1]]()
