"""Sample only G2 D0 pre-decision inputs. Save full views locally and blind projections separately."""

from collections import Counter
from inputs_v379 import ART, CACHE, fixed, read, digest, r, view, PREV
import json
from pathlib import Path


def windows(*, retrieval=False):
    source = r.DATA / "runs/local-v377g2/generation"
    records = {}
    for d in sorted(source.glob("D0-*/*")):
        events = read(d / "timeline.json")
        req = {
            read(p)["id"]: p.with_name("request.json") for p in d.glob("calls/OSA/*/response.json")
        }
        seen = set()
        for e in events:
            if e["event_type"] != "partner_decision" or e["source_event"] in seen:
                continue
            n = e["source_event"]
            seen.add(n)
            raw = read(req[e["request"]])
            s = view(d, events, n, raw, retrieval=retrieval)
            data = json.loads(raw["messages"][1]["content"])
            s["recent"] = {
                k: {
                    "status": v["progress"]["state"],
                    "steps": v["progress"]["steps"],
                    "recent_tools": v["progress"]["recent_tools"][-2:],
                    "edits": v["progress"]["source_edits"],
                }
                for k, v in data["members"].items()
                if k in s["organization"]["active"]
            }
            code = digest([379, d.name, d.parent.name, n])
            records[code] = dict(iid=d.name, arm=d.parent.name, window=n, state=s)
    return records


def brief(s):
    return dict(
        facts=s["facts"],
        triggers=s["triggers"],
        tools=s["tools"],
        requirements=[x[:140] for x in s["task"]["requirements"].values()],
        issue=s["task"]["issue"].split("<pr_description>")[-1][:230],
        active={
            k: [v.get("product", "owner"), v.get("input_case")]
            for k, v in s["organization"]["active"].items()
        },
        pending=s["organization"]["pending"],
        owner_seen=s["owner_known"],
        recent=s["recent"],
        signals=s["evidence"]["signals"],
        links=s["routable"],
        tree=s["artifact"]["tree"][:10],
    )


def prepare():
    all_rows = windows()
    select = []
    counts = Counter()
    # Five strata, oldest precedence. Keep disjoint decision points and limit concentration.
    for name, cond in [
        ("opening", {"start"}),
        ("returns", {"report", "patch"}),
        ("candidate", {"candidate"}),
        (
            "coordination",
            {"completion", "review_gap", "request", "repeated_input", "blocker", "check"},
        ),
        ("progress", {"closing", "no_new_product", "repeated_no_progress"}),
    ]:
        eligible = [
            k
            for k, x in sorted(all_rows.items())
            if set(x["state"]["triggers"]) & cond and k not in select
        ]
        used = set()
        for k in eligible:
            i = all_rows[k]["iid"]
            if i in used:
                continue
            select.append(k)
            used.add(i)
            counts[name] += 1
            all_rows[k]["stratum"] = name
            if counts[name] == 20:
                break
    assert len(select) == 100, counts
    panel = {f"Q{j:03}": all_rows[k] for j, k in enumerate(sorted(select), 1)}
    details = {
        k: dict(
            iid=v["iid"],
            arm=v["arm"],
            window=v["window"],
            stratum=v["stratum"],
            sha=digest(v["state"]),
        )
        for k, v in panel.items()
    }
    fixed(ART / "queries.json", details)
    fixed(CACHE / "queries.json", panel)
    candidates = read(PREV / "libraries.json")["MA"]
    # Stable identifiers and unchanged reusable payload. No hints about ranking.
    fixed(
        CACHE / "universe.json",
        {
            str(i): {
                k: c[k]
                for k in ("action", "expected", "recipient", "latest_useful_stage", "unless")
            }
            for i, c in enumerate(candidates)
        },
    )
    for j in range(3):
        fixed(
            CACHE / f"windows-{j}.json",
            {q: brief(row["state"]) for i, (q, row) in enumerate(panel.items()) if i % 3 == j},
        )
    print(len(all_rows), len({v["iid"] for v in panel.values()}), counts)


if __name__ == "__main__":
    prepare()
