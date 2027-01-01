"""Fresh tasks for the writer and policy, selected without reading scores."""

from collections import Counter
from pathlib import Path
import json
from inputs_v381 import ART as PREV, inputs, extract, project, read, fixed, digest, r, view
from recall_v381 import public, reference, PREV as LIB, OLD, bind, RULES, Hybrid, marker

ART = PREV.parent / "local-v383"
CACHE = r.CODE / "runs/v383"
RUNS = r.DATA / "runs"


def legacy(d, ev, n, req):
    data = json.loads(req["messages"][1]["content"])
    data.setdefault("pending_returns", [])
    return view(
        d,
        ev,
        n,
        dict(
            req, messages=[req["messages"][0], dict(req["messages"][1], content=json.dumps(data))]
        ),
    )


def writer():
    pool = []
    for d in sorted((RUNS / "local-v374/generation/D-37401").glob("*")):
        ev, paths = inputs(d)
        for e in ev:
            if e["event_type"] != "decision_window":
                continue
            n = e["event_id"]
            x = extract(d, ev, paths, n, state_view=legacy)
            if not x:
                continue
            p, ctx = x
            data, refs = project(p, ev, n, ctx["routable"])
            if not data["AFTER"]:
                continue
            before = data["BEFORE"]
            if "pending_returns" not in ctx:
                before["pending_return_count"] = None
            before["public_requirements"] = dict(list(ctx["requirements"].items())[:4])
            # The historical v374 arm was D, not D0. Keep real event numbers.
            refs = {
                k: (
                    {a: b.replace("D0:", "D:") for a, b in v.items()}
                    if k == "labels"
                    else v.replace("D0:", "D:")
                )
                for k, v in refs.items()
            }
            pool.append((digest([383, d.name, n]), d, n, data, refs))
    selected = {}
    for category, triggers in [
        ("return", {"report", "patch"}),
        (
            "coordination",
            {"completion", "review_gap", "request", "repeated_input", "blocker", "check"},
        ),
        ("closing", {"closing"}),
        ("progress", {"no_new_product"}),
        ("candidate", {"candidate"}),
        ("opening", {"start"}),
        ("remaining", set()),
    ]:
        nrows = 0
        for _, d, n, data, refs in sorted(pool):
            if d.name in selected or (
                triggers and not triggers.intersection(data["BEFORE"]["triggers"])
            ):
                continue
            selected[d.name] = (category, n, data, refs)
            nrows += 1
            if triggers and nrows == 4:
                break
    return selected


def policy(exclude):
    cards = read(LIB / "libraries.json")["MA"]
    assert digest(cards) == read(OLD / "library-guards.json")["library"]
    engine = Hybrid(bind(cards, RULES))
    _, refs = reference()
    pool = []
    for stage in ["371g2", "372g3"]:
        for d in sorted((RUNS / f"local-v{stage}/generation").glob("D0-*/*")):
            if d.name in exclude or not (d / "timeline.json").exists():
                continue
            seen = set()
            windows = set()
            for z in public(d):
                if z["retry"] or z["window"] in windows:
                    continue
                windows.add(z["window"])
                st = z["state"]
                pred = engine.propose(st, "hybrid", [x[:4] for x in refs], seen)
                ids = pred["display"]
                seen.update((i, marker(st)) for i in ids)
                group = (
                    "opening"
                    if "start" in st["triggers"]
                    else "candidate"
                    if "candidate" in st["triggers"]
                    else "other"
                )
                pool.append(
                    (digest([383, z["request"]]), group, d.name, z["request"], ids, z["window"])
                )
    selected = {}
    for cat, limit in [("candidate", 10), ("other", 10), ("opening", 10), ("control", 4)]:
        nrows = 0
        for _, tag, iid, path, ids, n in sorted(pool):
            if (
                iid in selected
                or (cat == "control" and ids)
                or (cat != "control" and (not ids or tag != cat))
            ):
                continue
            selected[iid] = (cat, path, n, ids)
            nrows += 1
            if nrows == limit:
                break
    return selected


def main():
    ART.mkdir(exist_ok=True)
    CACHE.mkdir(exist_ok=True, parents=True)
    used = {v["iid"] for v in read(PREV / "retrieval.json")["confirmation"].values()}
    used.update(Path(v["source"]).name for v in read(PREV / "source.json")["cases"].values())
    w = writer()
    assert not used.intersection(w)
    z = policy(used | set(w))
    print("writer", len(w), Counter(x[0] for x in w.values()))
    print("policy", len(z), Counter(x[0] for x in z.values()), Counter(i.split("__")[0] for i in z))
    assert len(w) >= 20 and len(z) >= 24
    fixed(
        CACHE / "writer.json",
        {
            f"N{i:02}": dict(iid=iid, group=g, window=n, data=x, refs=refs)
            for i, (iid, (g, n, x, refs)) in enumerate(w.items(), 1)
        },
    )
    fixed(
        CACHE / "panel.json",
        {
            f"Z{i:02}": dict(iid=iid, group=g, window=n, request=p, ids=ids)
            for i, (iid, (g, p, n, ids)) in enumerate(z.items(), 1)
        },
    )


if __name__ == "__main__":
    main()
