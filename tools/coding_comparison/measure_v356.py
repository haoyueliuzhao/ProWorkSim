"""One locked submission per task, method and seed. No best-of-two reporting."""

from collections import Counter, defaultdict
from statistics import mean
from pathlib import Path
from hashlib import sha256
import json
from measure_v351 import load
from measure_v355 import mechanics


def outcomes(term, grade):
    finished = term.get("finished")
    code = grade.get("resolved")
    if type(code) is not bool:
        code = None
    success = False if finished is False or code is False else True if finished and code else None
    return dict(code=code, delivery=finished, success=success)


def count(path):
    c = Counter()
    for file in path.glob("calls/*/*/response.json"):
        response = load(file)
        usage = response["usage"]
        snap = load(file.with_name("snapshot.json"))
        c.update(
            inputs=usage["prompt_tokens"],
            outputs=usage["completion_tokens"],
            requests=1,
            model_roundtrip_seconds=snap.get("service_roundtrip", 0),
            tool_calls=len(response["choices"][0]["message"].get("tool_calls") or []),
        )
        if file.parents[1].name == "OSA":
            c["osa_tokens"] += usage["total_tokens"]
    return c


def cell(root, iid, arm, info):
    d = root / "generation" / arm / iid
    grade = load(root / "scores" / arm / iid / "score.json")
    meta = load(d / "arm.json")
    term = load(d / "terminal.json")
    row = dict(
        task=iid,
        arm=arm,
        group=info["group"],
        seed=info["seed"],
        **outcomes(term, grade),
        reason=grade.get("reason"),
        terminal=term.get("termination"),
    )
    paths = [d / "search-0", d / "search-1"] if info["group"] == "P2" else [d]
    chosen = load(d / "selection.json").get("chosen", 0)
    usage = Counter()
    for path in paths:
        usage.update(count(path))
    if info["group"] == "M0":
        usage.update(count(root / "opening" / str(info["seed"]) / iid))
    tokens = usage["inputs"] + usage["outputs"]
    row.update(usage=usage, tokens=tokens, seconds=meta.get("seconds"), closed=bool(meta and term))
    if not row["closed"]:
        return row
    raw = load(d / "prediction.json")["model_patch"].encode("utf-8", "surrogateescape")
    if (
        tokens != meta["logical"]
        or tokens != term["tokens"]
        or sha256(raw).hexdigest() != term["digest"]
    ):
        raise ValueError(f"{arm} {iid} usage/patch mismatch")
    path = paths[chosen]
    if info["group"] != "M0":
        row.update(empty=not raw, chosen=chosen)
        return row
    events = load(path / "timeline.json")
    org = load(path / "organization.json")
    reg = org["registry"]
    links = [
        dict(x, patch=bool(reg["items"][x["artifact"]]["files"])) for x in reg["receipts"].values()
    ]
    c = mechanics(events, term["tree"], links, org)
    row.update(
        mechanics=c,
        empty=not raw,
        chosen=chosen,
        attachment_verification=sum(
            bool(x["tested_on_export"] and x["files_in_export"] and x["integrated"]) for x in links
        ),
    )
    return row


def ratio(x, y):
    return x / y if y else None


def summarize(rows):
    c = Counter()
    for x in rows:
        c.update(x.get("mechanics", {}))
    cost = sum(x["tokens"] for x in rows)
    elapsed = sum(x["seconds"] or 0 for x in rows)
    n = sum(x["success"] is True for x in rows)
    return dict(
        planned=len(rows),
        closed=sum(r["closed"] for r in rows),
        **{
            key: dict(
                confirmed=sum(x[key] is True for x in rows),
                unknown=sum(x[key] is None for x in rows),
            )
            for key in ("code", "delivery", "success")
        },
        total_tokens=cost,
        seconds=elapsed,
        tokens_per_success=ratio(cost, n),
        seconds_per_success=ratio(elapsed, n),
        mechanics=c,
        adoption_per_sent=ratio(c["applied"], c["patch"]),
        source_retention_per_sent=ratio(c["retained_source"], c["patch"]),
        same_version_pass_per_closed=ratio(
            sum(bool(x.get("mechanics", {}).get("exact_pass")) for x in rows),
            sum("mechanics" in x for x in rows),
        ),
    )


def paired(rows, a, b, k):
    cells = {(x["task"], x["seed"], x["group"]): x[k] for x in rows}
    by_task = defaultdict(list)
    for (iid, seed, g), v in cells.items():
        if g == a and v is not None and (other := cells.get((iid, seed, b))) is not None:
            by_task[iid].append(int(v) - int(other))
    flat = [v for xs in by_task.values() for v in xs]
    complete = [mean(xs) for xs in by_task.values() if len(xs) == 2]
    return dict(
        paired=len(flat),
        wins=flat.count(1),
        ties=flat.count(0),
        losses=flat.count(-1),
        complete_issues=len(complete),
        issue_average=mean(complete) if complete else None,
    )


def measure(root, plan):
    rows = [cell(root, iid, arm, plan["arms"][arm]) for iid, arm in plan["jobs"]]
    return dict(
        rows=rows,
        groups={g: summarize([x for x in rows if x["group"] == g]) for g in ("S0", "M0", "P2")},
        paired={
            f"{a}-{b}": {k: paired(rows, a, b, k) for k in ("code", "delivery", "success")}
            for a, b in (("M0", "S0"), ("P2", "S0"), ("M0", "P2"))
        },
        ADPR=None,
        DRS=None,
        reason="No predeclared executable dependency probes on this panel.",
    )


if __name__ == "__main__":
    print(
        json.dumps(
            measure(Path("runs/local-v356"), load(Path("artifacts/local-v356/protocol.json")))[
                "groups"
            ],
            indent=2,
        )
    )
