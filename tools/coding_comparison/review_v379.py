"""Do not repair invalid generated lessons. Present the same masked candidates to independent judges."""

import re, sys
from collections import Counter
from inputs_v379 import ART, CACHE, read, fixed, r, digest

FIELDS = set(
    "situation trigger preconditions action advice expected recipient latest unless counterexample source basis".split()
)


def check(x, c):
    if c is None:
        return "abstain"
    if (
        not isinstance(c, dict)
        or set(c) != FIELDS
        or not all(
            isinstance(c[k], str) and c[k].strip() for k in FIELDS - {"source", "preconditions"}
        )
    ):
        return "schema"
    for k in ["source", "preconditions"]:
        if (
            not isinstance(c[k], list)
            or not c[k]
            or not all(isinstance(v, str) for v in c[k])
            or len(set(c[k])) != len(c[k])
        ):
            return "bad_" + k
    s = x["before"]
    refs = c["source"]
    if not set(refs) <= x["events"].keys() or not set(
        re.findall(r"\b(?:D0|S):\d+", c["basis"])
    ) <= set(refs):
        return "reference"
    if sorted(refs, key=lambda v: (v.split(":")[0], int(v.split(":")[1]))) != refs:
        return "ordering"
    if not any(
        k in x["decision"]
        and x["events"][k]["event_type"] in {"partner_decision", "organization_result"}
        for k in refs
    ):
        return "missing_decision"
    if not any(
        k in x["later"] + x["owner_followup"]
        and x["events"][k]["actor"] in "ABCD"
        and x["events"][k]["event_type"] not in ("assignment_presented", "context_presented")
        for k in refs
    ):
        return "missing_followup"
    if c["trigger"] not in s["triggers"]:
        return "trigger"
    if not set(c["preconditions"]) <= set(s["facts"]):
        return "precondition"
    a = c["action"]
    if a not in s["tools"]:
        return "operation"
    if a in ("REVISE_ASSIGNMENT", "END", "PAUSE") and "peers" not in s["facts"]:
        return "inactive"
    if a == "ROUTE" and not s["routable"]:
        return "no_route"
    if re.search(r"\b(?:wait|await)\b", c["advice"], re.I) and not {
        "awaiting_peer",
        "active_return",
        "has_time",
    } <= set(c["preconditions"]):
        return "unsupported_wait"
    reusable = " ".join(c[k] for k in FIELDS - {"source", "basis", "preconditions"})
    if re.search(r"\b(?:[FVPR]\d+|(?:D0|S):\d+|[0-9a-f]{10,})\b|instance_", reusable):
        return "leak"
    if len(c["advice"].split()) > 30:
        return "length"
    # Material IDs claimed in factual prose must occur in public records.
    import json

    for key in re.findall(r"\b[FV]\d+\b", c["basis"]):
        if key not in re.findall(r"\b[FV]\d+\b", json.dumps([s, *[x["events"][i] for i in refs]])):
            return "unknown_material"
    return "eligible"


def inputs():
    astr = {}
    for p in sorted(CACHE.glob("astra-?.json")):
        rows = read(p)
        assert not rows.keys() & astr.keys()
        astr.update(rows)
    assert astr.keys() == read(ART / "source.json")["cases"].keys()
    return astr, {
        p.parent.name: read(p)
        for p in (r.DATA / "runs/local-v379m/generation/M9").glob("*/summary.json")
    }


def prepare(start, end):
    astr, local = inputs()
    current = CACHE / f"key-{start}.json"
    if current.exists():
        batch = {v["window"] for v in read(current).values() if v["arm"] == "M9"}
        local = {w: local[w] for w in batch}
    already = {
        (v["arm"], v["window"])
        for p in CACHE.glob("key-*.json")
        if int(p.stem.split("-")[1]) < start
        for v in read(p).values()
    }
    ids = sorted(astr)
    panels = {}
    mapping = {}
    for i in ids:
        x = read(CACHE / f"inputs/{i}.json")
        for tag, c in [("M9", local.get(i, {}).get("card")), ("MA", astr[i])]:
            if (
                (tag, i) in already
                or (tag == "M9" and i not in local)
                or (tag == "MA" and int(i[1:]) > end)
            ):
                continue
            k = "J" + digest([379, i, c, tag])[:10]
            result = "invalid_json" if tag == "M9" and local[i].get("invalid") else check(x, c)
            mapping[k] = dict(window=i, arm=tag, gate=result)
            if result != "eligible":
                continue
            b = x["before"]
            panels[k] = dict(
                draft=c,
                before={
                    k: b[k]
                    for k in [
                        "facts",
                        "triggers",
                        "tools",
                        "organization",
                        "routable",
                        "owner_known",
                        "artifact",
                    ]
                },
                events={
                    a: {q: v for q, v in x["events"][a].items() if q not in ["event_id", "time"]}
                    for a in dict.fromkeys(x["decision"] + c["source"])
                },
            )
    fixed(CACHE / f"key-{start}.json", mapping)
    fixed(CACHE / f"blind-{start}.json", dict(sorted(panels.items())))
    print(start, len(panels), Counter((v["arm"], v["gate"]) for v in mapping.values()))


if __name__ == "__main__":
    prepare(*map(int, sys.argv[1:]))
