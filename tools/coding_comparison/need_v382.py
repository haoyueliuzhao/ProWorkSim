"""Independent pre-decision screen. No treatment, model proposals, outcomes or old judgments."""

from plan_v382 import CACHE, ART, DATA, read, fixed, digest
import sys
import json
from collections import Counter


def extract(*, requests=None, cache=CACHE, version=382):
    packets = {}
    idx = {}
    if requests is None:
        requests = {f"Z{n:02}": read(DATA / f"decisions/Z{n:02}B.json") for n in range(1, 31)}
    for q, req in requests.items():
        data = json.loads(req["messages"][1]["content"])
        assert "experience" not in data
        uid = digest(["review", version, q])[:9]
        idx[uid] = q
        short = {
            k: data[k]
            for k in (
                "issue",
                "requirements",
                "team_budget_left",
                "triggers",
                "active_assignments",
                "owner_tree",
                "owner_progress",
                "current_priority",
                "open_checks",
                "reported_to_owner",
                "routable",
                "candidate_id",
                "progress_view",
            )
        }
        short["members"] = {
            k: dict(
                status=v["status"],
                stage=v["stage"],
                task=v["task"],
                progress={
                    x: v["progress"][x]
                    for x in ("state", "steps", "source_edits", "blocker", "recent_tools")
                    if x in v["progress"]
                },
            )
            for k, v in data["members"].items()
        }
        short["reports"] = [
            dict(
                id=x["id"],
                author=x["author"],
                recipient=x["recipient"],
                current_owner_version=x["version"] == data["owner_tree"],
                claim=x["claim"][:240],
            )
            for x in data["findings"]
            if x["id"] in data["reported_to_owner"]
        ]
        short["available"] = {
            t["function"]["name"]: t["function"]["parameters"]["properties"]
            .get("member", {})
            .get("enum")
            for t in req["tools"]
        }
        short["correction"] = data.get("correction")
        packets[uid] = short
    fixed(cache / "need.json", dict(sorted(packets.items())))
    fixed(cache / "need-map.json", idx)


def report(*, cache=CACHE, art=ART):
    labels = read(cache / "need-map.json")
    packets = read(cache / "need.json")
    reviews = [read(cache / f"need-{a}.json") for a in "ab"]
    assert labels.keys() == reviews[0].keys() == reviews[1].keys() == packets.keys()
    out = {}
    for k, q in labels.items():
        votes = [v[k] for v in reviews]
        assert all(v["need"] in ("yes", "no", "unknown") and v["reason"] for v in votes)
        need = votes[0]["need"] if votes[0]["need"] == votes[1]["need"] else "disagree"
        out[q] = dict(need=need, reviews=votes, sha=digest(packets[k]))
    fixed(art / "need.json", out)
    print(Counter(x["need"] for x in out.values()))


if __name__ == "__main__":
    {"extract": extract, "report": report}[sys.argv[1]]()
