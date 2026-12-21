"""End-of-queue metrics for v355. Missing outcomes never become failures or extra trials."""

from collections import Counter, defaultdict
from statistics import mean
from pathlib import Path
import json
from measure_v351 import measure as core, load
from measure_v353 import contrast
from probes_v346 import measure as probes


def mechanics(events, tree, links, org):
    counts = Counter()
    reads = set()
    for e in events:
        kind = e["event_type"]
        if kind == "assessment":
            counts["osa_tokens"] += e["tokens"]
            counts["osa_requests"] += 1
            counts["osa_" + e["status"]] += 1
            if e.get("snapshot", {}).get("stage") == "resolution":
                counts["conflict_resolution"] += 1
            if e.get("decision", {}).get("action") == "ABSTAIN":
                counts["abstain"] += 1
        elif kind == "graph_commit":
            ops = set(e["operations"])
            counts["kept"] += int(ops == {"KEEP"})
            counts["structure"] += int("CHANGE_STRUCTURE" in ops)
            counts["schedule"] += int("SET_SCHEDULE" in ops)
            counts["joint"] += int({"CHANGE_STRUCTURE", "SET_SCHEDULE"} <= ops)
        elif kind == "file_view_attempt":
            key = e["actor"], e["path"], e["project_version"]
            counts["views"] += 1
            counts["repeats"] += int(key in reads)
            reads.add(key)
        elif (
            kind == "check_result"
            and e["project_version"] == tree
            and e.get("tests")
            and e["status"] in ("passed", "failed")
        ):
            counts["exact_checks"] += 1
            counts["exact_pass"] += int(e["status"] == "passed")
        elif kind == "commit_failed":
            counts["commit_errors"] += 1
        elif kind == "context_presented":
            counts["focus_presented"] += bool(e.get("focus"))
        elif kind == "transition" and e["status"] == "ACTIVE":
            counts["active"] += 1
    for x in links:
        counts["sent"] += 1
        counts["shown"] += bool(x["file_seen"] if x["patch"] else x["seen"])
        counts["declared"] += bool(x["reported_use"])
        if not x["patch"]:
            continue
        counts["patch"] += 1
        counts["applied"] += bool(x["applied"])
        counts["integrated"] += bool(x["integrated"])
        if not (x["integrated"] and x["files_in_export"]):
            continue
        counts["retained"] += 1
        files = org["registry"]["items"][x["artifact"]]["files"]
        if any(
            p.startswith(("django/", "sphinx/", "sympy/", "lib/matplotlib/"))
            and p.endswith((".py", ".pyx"))
            and not set(p.split("/")[:-1]) & {"test", "tests", "testing"}
            and not Path(p).name.startswith("test_")
            for p in files
        ):
            counts["retained_source"] += 1
    return counts


def measure(root, plan):
    result = core(root, plan)
    blocks = defaultdict(dict)
    groups = defaultdict(Counter)
    for row in result["rows"]:
        d = root / "generation" / row["arm"] / row["task"]
        events = load(d / "timeline.json") or []
        first = max([e["event_id"] for e in events if e["event_type"] == "resume"] or [0])
        terminal = load(d / "terminal.json")
        c = mechanics(
            events[first:], terminal.get("tree"), row["links"], load(d / "organization.json")
        )
        c["delivered_with_partner_source"] = int(bool(row["delivered"] and c["retained_source"]))
        c["same_tree_pass_but_wrong"] = int(row["code"] is False and bool(c["exact_pass"]))
        row["mechanics"] = c
        groups[row["arm"]].update(c)
        if row["code"] is not None:
            assert terminal["finished"] == (terminal["delivery_status"] == "DELIVERED")
            blocks[row["task"]][row["arm"]] = row
    result["mechanics"] = groups
    paired = {}
    for iid, rows in blocks.items():
        if rows.keys() != plan["arms"].keys():
            continue
        assert len({r["opening"]["hash"] for r in rows.values()}) == 1
        paired[iid] = {
            k: contrast({a: r[k] for a, r in rows.items()})
            for k in ("code", "delivered", "logical", "seconds")
        }
    result["complete_blocks"] = paired
    result["contrasts"] = (
        {
            k: {
                name: mean(r[k][name] for r in paired.values())
                for name in next(iter(paired.values()))[k]
            }
            for k in ("code", "delivered", "logical", "seconds")
        }
        if paired
        else {}
    )
    result["behavioral_dependency_metrics"] = probes(None, None, [])
    for group in result["groups"].values():
        group["missing"] = group["n"] - group["known"]
        group["correct_over_planned"] = group["correct"] / group["n"]
    return result


if __name__ == "__main__":
    data = measure(Path("runs/local-v355"), load(Path("artifacts/local-v355/protocol.json")))
    print(json.dumps(dict(groups=data["groups"], paired=data["contrasts"]), indent=2))
