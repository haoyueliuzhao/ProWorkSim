"""Block-wise paired factor estimates. Runs, not messages, own their token charges."""

from collections import Counter, defaultdict
from statistics import mean
from pathlib import Path
import json
from measure_v351 import measure as core, load
from probes_v346 import measure as probes

NAMES = ("G00", "G01", "G10", "G11")


def contrast(scores):
    a, b, c, d = (scores[k] for k in NAMES)
    return dict(schedule=b - a, structure=c - a, interaction=d - c - b + a, combined=d - a)


def aggregate(rows):
    blocks = defaultdict(dict)
    for x in rows:
        if x["code"] is not None:
            blocks[x["task"], x["seed"]][x["arm"][:3]] = x
    paired = {}
    for k, g in blocks.items():
        if set(g) != set(NAMES):
            continue
        if len({v["opening"]["hash"] for v in g.values()}) != 1:
            raise ValueError("unequal opening")
        paired[k] = dict()
        for name in ("code", "delivered", "sdk_correct", "logical", "seconds"):
            paired[k][name] = contrast({a: x[name] for a, x in g.items()})
        # Sensitivity only, not a monetary price or a tuned utility.
        for weight in [0.01, 0.05, 0.10]:
            paired[k][f"net_{weight}"] = contrast(
                {a: int(x["delivered"]) - weight * x["logical"] / 1e6 for a, x in g.items()}
            )

    def avg(groups):
        return (
            {
                k: {factor: mean(r[k][factor] for r in groups) for factor in v}
                for k, v in groups[0].items()
            }
            if groups
            else {}
        )

    tasks = {
        task: avg([v for (i, s), v in paired.items() if i == task])
        for task, _ in paired
        if sum(i == task for i, s in paired) == 2
    }
    return dict(
        complete_blocks=len(paired),
        complete_tasks=len(tasks),
        two_seed_task_average=avg(list(tasks.values())),
        single_seed={
            seed: avg([v for (_, s), v in paired.items() if s == seed]) for seed in (320, 321)
        },
        per_task=tasks,
    )


def measure(root, plan):
    result = core(root, plan)
    for x in result["rows"]:
        path = root / "generation" / x["arm"] / x["task"]
        term = load(path / "terminal.json")
        org = load(path / "organization.json")
        t = load(path / "timeline.json") or []
        start = max((e["event_id"] for e in t if e["event_type"] == "resume"), default=0)
        seq = t[start:]

        def events(k):
            return [e for e in seq if e["event_type"] == k]

        x["sdk_correct"] = (
            bool(term.get("sdk_finished") and x["code"]) if x["code"] is not None else None
        )
        x["delivery_status"] = term.get("delivery_status")
        x["states"] = Counter(e["status"] for e in events("delivery_state"))
        x["scheduled"] = sum(bool(e["order"]) for e in events("proposal"))
        x["requested_focus"] = sum(
            bool(e.get("decision", {}).get("focus_events")) for e in events("assessment")
        )
        x["structure_commits"] = sum(
            bool(set(t[e["source_event"] - 1]["structural"]) - {"D7"})
            for e in events("graph_commit")
        )
        x["commit_failures"] = len(events("commit_failed"))
        x["osa_after_open_tokens"] = sum(e["tokens"] for e in events("assessment"))
        x["action_tokens"] = Counter()
        for e in events("action"):
            x["action_tokens"][e["actor"]] += e["tokens"]
        reads = Counter(
            (e["actor"], e["path"], e["project_version"]) for e in events("file_view_attempt")
        )
        x["repeated_view_attempts"] = sum(reads.values()) - len(reads)
        x["all_view_attempts"] = sum(reads.values())
        x["dependency_waits"] = []
        blocked = {}
        for e in seq:
            if e["event_type"] == "mismatch" and e["target"].startswith("waiting/"):
                blocked[e["event_id"]] = dict(edge=e["target"], start=e["event_id"], end=None)
            if e["event_type"] == "mismatch_end" and e["source_event"] in blocked:
                blocked[e["source_event"]]["end"] = e["event_id"]
        x["dependency_waits"] = list(blocked.values())
        reg = org.get("registry", {})

        def delay(i, j):
            return t[j - 1]["observed_time"] - t[i - 1]["observed_time"] if i and j else None

        for link in x["links"]:
            item = reg["items"][link["artifact"]]
            link["files"] = list(item["files"])
            link["kinds"] = item["kinds"]
            shown = link["file_seen"] if link["patch"] else link["seen"]
            link["seconds_to_present"] = delay(link["sent"], shown)
            link["seconds_to_application"] = delay(shown, link["applied"])
            link["seconds_to_integration"] = delay(link["sent"], link["integrated"])
        x["integrations"] = sum(bool(q["integrated"]) for q in x["links"])
        x["retained_integrations"] = sum(
            bool(q["integrated"] and q["files_in_export"]) for q in x["links"]
        )
        x["assessment_by_status"] = Counter(
            e.get("decision", {}).get("action", "invalid") for e in events("assessment")
        )
    result["paired"] = aggregate(result["rows"])
    result["behavioral_dependency_metrics"] = probes(None, None, [])
    return result


if __name__ == "__main__":
    out = measure(Path("runs/local-v353"), load(Path("artifacts/local-v353/protocol.json")))
    print(json.dumps(dict(groups=out["groups"], paired=out["paired"]), indent=2))
