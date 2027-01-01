"""Legacy, lexical and state-conditioned controls on fixed timelines."""

from collections import defaultdict
from inputs_v381 import ART, CACHE, read, fixed, digest, r
from inputs_v380 import OLD, ART as LAST, PREV
from windows_v379 import windows, brief
from retrieve_v379 import bind, RULES
from proworksim_coding.recall import Hybrid, marker, descriptor
from proworksim_coding.advice import transfer
from proworksim_coding.transfer_r2 import state
import json


def ident(v):
    return v["iid"], v["arm"], v["window"]


def public(d):
    events = read(d / "timeline.json")
    paths = {
        read(f)["id"]: f.with_name("request.json") for f in d.glob("calls/OSA/*/response.json")
    }
    for e in events:
        if e["event_type"] != "partner_decision" or e["request"] not in paths:
            continue
        n = e["source_event"]
        req = read(paths[e["request"]])
        data = json.loads(req["messages"][1]["content"])
        if "experience" in data:
            raise ValueError("contaminated source")
        data.setdefault("pending_returns", [])  # Never infer a pending item in older data.
        menu = [x["function"]["name"] for x in req["tools"]]
        s = state(data, menu, events[: n - 1], retrieval=True)
        s.update(
            owner_known=[
                dict(id=x["id"], tree=x["version"], claim=x["claim"][:130])
                for x in data["findings"]
                if x["id"] in data["reported_to_owner"]
            ][-3:],
            routable=data["routable"],
            recent={
                k: {
                    "status": v["progress"]["state"],
                    "steps": v["progress"]["steps"],
                    "edits": v["progress"]["source_edits"],
                    "recent_tools": v["progress"]["recent_tools"][-2:],
                }
                for k, v in data["members"].items()
                if k in s["organization"]["active"]
            },
        )
        yield dict(
            iid=d.name,
            arm=d.parent.name,
            window=n,
            state=s,
            request=str(paths[e["request"]].relative_to(r.DATA / "runs")),
            retry=bool(data.get("correction")),
            completed=any(
                x["event_type"] == "assignment_result"
                and x["status"] in ("reported", "artifact_only", "no_new_evidence")
                for x in events[: n - 1]
            ),
        )


def confirmation():
    rows = []
    seen = set()
    for stage in ["372g3", "371g2", "371g1"]:
        for d in sorted((r.DATA / f"runs/local-v{stage}/generation").glob("D0-*/*")):
            if d.name in seen or not (d / "timeline.json").exists():
                continue
            xs = list(public(d))
            if xs:
                rows.extend(xs)
                seen.add(d.name)
    # Selection depends on the observed menu and history only.
    chosen = {}
    tasks = set()
    for tag, cond in [
        ("invalid_feedback", lambda x: x["retry"]),
        ("finished_peer", lambda x: x["completed"] and "peers" in x["state"]["facts"]),
        (
            "routing",
            lambda x: "ROUTE" in x["state"]["tools"] and "multiple_peers" in x["state"]["facts"],
        ),
        ("candidate", lambda x: "candidate" in x["state"]["triggers"]),
        ("solo", lambda x: "solo" in x["state"]["facts"] and "start" not in x["state"]["triggers"]),
        ("opening", lambda x: "start" in x["state"]["triggers"]),
    ]:
        hit = 0
        for x in sorted(
            rows,
            key=lambda x: (not x["iid"].startswith("sympy"), digest([381, ident(x), x["request"]])),
        ):
            if x["iid"] in tasks or not cond(x) or x["retry"] != (tag == "invalid_feedback"):
                continue
            chosen[x["request"]] = (f"Z{len(tasks) + 1:02}", tag)
            tasks.add(x["iid"])
            hit += 1
            if hit == 5:
                break
        print(tag, hit)
    assert len(tasks) == 30
    # No double retrieval for a rejected decision. For explicitly sampled
    # corrections, retain only the corrected prompt at that window.
    targets = {ident(x): x["request"] for x in rows if x["request"] in chosen}
    kept = set()
    panel = []
    for row in rows:
        k = ident(row)
        if row["iid"] not in tasks or k in kept or targets.get(k, row["request"]) != row["request"]:
            continue
        kept.add(k)
        if row["request"] in chosen:
            row["q"], row["group"] = chosen[row["request"]]
        panel.append(row)
    return panel


def reference():
    old = read(OLD / "queries.json") | read(OLD / "additional.json")
    tags = read(OLD / "relevance.json") | read(OLD / "extra-relevance.json")
    dev = old | read(LAST / "predictions.json") | read(LAST / "predictions-next.json")
    groups = {ident(v): k for k, v in dev.items()}
    history = list(windows(retrieval=True).values())
    lookup = {ident(v): v["state"] for v in history}
    repos = {x["iid"]: x["repo"] for x in read(OLD.parent / "local-v376/catalog.json")["rows"]}
    refs = [
        (
            q,
            descriptor(lookup[ident(v)]),
            set(tags[q]["yes"]),
            set(range(51)) - set(tags[q]["yes"]) - set(tags[q]["unknown"]),
            repos[v["iid"]],
        )
        for q, v in old.items()
    ]
    for v in history:
        v["repo"] = repos[v["iid"]]
        if ident(v) in groups:
            v["q"] = groups[ident(v)]
    return history, refs


def replay(rows, base, refs):
    hist = defaultdict(list)
    seen = defaultdict(set)
    past = defaultdict(set)
    result = {}
    engine = Hybrid(base)
    index = {c["id"]: j for j, c in enumerate(base)}
    for x in rows:
        s = x["state"]
        run = ident(x)[:2]
        stamp = marker(s)
        methods = {}
        for mode in ["legacy", "bm25", "hybrid"]:
            key = run + (mode,)
            if mode == "legacy":
                items, meta = transfer(
                    base, [dict(kind=k, event=x["window"]) for k in s["triggers"]], hist[key]
                )
                hist[key].append(dict(experience_ids=[c["id"] for c in items], **meta))
                shown = [index[c["id"]] for c in items]
                p = dict(display=shown, top=shown)
            else:
                neighbors = [v[:4] for v in refs if v[4] != x.get("repo")]
                p = engine.propose(s, mode, neighbors, seen[key])
            p["repeated"] = [j for j in p["display"] if (j, stamp) in seen[key]]
            p["changed_prior"] = sorted(j for j in past[key] if (j, stamp) not in seen[key])
            seen[key].update((j, stamp) for j in p["display"])
            past[key].update(p["display"])
            methods[mode] = p
        if "q" in x:
            result[x["q"]] = methods
    return result


def main():
    panel = confirmation()
    hist, refs = reference()
    cards = read(PREV / "libraries.json")["MA"]
    assert digest(cards) == read(OLD / "library-guards.json")["library"]
    base = bind(cards, RULES)
    frozen = {x["q"]: {k: v for k, v in x.items() if k != "state"} for x in panel if "q" in x}
    fixed(CACHE / "confirmation.json", panel)
    fixed(CACHE / "judge-input.json", {x["q"]: brief(x["state"]) for x in panel if "q" in x})
    fixed(
        ART / "retrieval.json",
        dict(
            confirmation=frozen,
            development=replay(hist, base, refs),
            heldout=replay(panel, base, refs),
        ),
    )


if __name__ == "__main__":
    main()
