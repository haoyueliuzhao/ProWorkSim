"""Reduce SDK traces by outer method and compare public task histories separately."""

from collections import Counter
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/coding-surface-r3/audit"


def read(path):
    return json.loads(path.read_bytes())


def summarize(trace):
    calls = Counter()
    inside = Counter()
    for step in trace["steps"]:
        calls.update(step["step"])
        inside.update(step["within_dispatch"])

    def measure(name, klass):
        match = [k for k in calls if k.endswith("." + name)]
        return dict(
            first_class=klass,
            entries=calls[klass + "." + name],
            inside_dispatch=inside[klass + "." + name],
            implementations=len(match),
            including_super=sum(calls[k] for k in match),
        )

    roots = {
        "_tool_project_action": "software_team_v329.World",
        "_tool_definitions": "software_team_v329.World",
        "_validate_arguments": "software_assignment_contract.World",
        "_action_dynamic_status": "software_team_v316.World",
        "_action_delivery_checklist": "software_assignment_contract.World",
        "_action_delivery_readiness": "software_team_v328_3.World",
        "_review_needed": "software_evidence_v262.World",
        "_action_work_readiness": "software_fair_delivery_v245.FairWorld",
        "_bundle": "software_organization_world_v216.World",
        "load": "software_runtime_performance_v217_2.CachedStore",
        "save": "software_organization_performance_v214.CachedStore",
        "put": "storage.Store",
    }
    return dict(
        world_classes=trace["world_classes"],
        reached=len(trace["world_reached"]),
        state_bytes=[trace["steps"][0]["before_bytes"], trace["steps"][-1]["after_bytes"]],
        calls={name: measure(name, cls) for name, cls in roots.items()},
        dispatch_methods_by_step=[
            sum(n for k, n in row["within_dispatch"].items() if k.endswith("._tool_project_action"))
            for row in trace["steps"]
        ],
        old_submit_methods=sum(
            v for k, v in calls.items() if k.endswith("._action_submit_integration")
        ),
    )


def history(version):
    tasks = {}
    totals = Counter()
    for ep in sorted((ROOT / ("runs/local-" + version) / "generation/Q-D").glob("*/episode")):
        fields = Counter()
        for row in read(ep / "boundary.json")["outcomes"]:
            if not (row.get("response") or {}).get("ok"):
                continue
            decision = row.get("decision") or {}
            name = decision.get("action")
            if name == "fix_patch":
                name = "bound" if decision["arguments"].get("task_ids") else "unbound"
            if name in {
                "bound",
                "unbound",
                "complete_work",
                "complete_evidence",
                "integrate_patch",
            }:
                fields[name] += 1
        for f in (ep / "decisions").glob("*/decision.json"):
            for op in read(f).get("completed", []):
                if op["operation"] in {"DEPEND", "REORDER", "REMOVE_DEPENDENCY"}:
                    fields[op["operation"]] += 1
        tasks[ep.parent.name] = fields
        totals.update(fields)
    assert len(tasks) == 8
    return dict(totals=totals, tasks=tasks)


if __name__ == "__main__":
    traces = {v: read(OUT / (v + ".json")) for v in ("v331", "v332")}

    def actions(t):
        return [[s["actor"], s["tool"]] for s in t["steps"]]

    assert actions(traces["v331"]) == actions(traces["v332"])
    dep = read(OUT / "dependency.json")
    assert dep["same_published_source"] and not dep["after_completion"]["edit"]
    assert dep["steps"][-1]["available_edits"] and dep["terminal"] == "DELIVERED"
    results = dict(
        actions=actions(traces["v332"]),
        pair={v: summarize(t) for v, t in traces.items()},
        dependency_cache_steps=sum((Counter(row["caches"]) for row in dep["steps"]), Counter()),
        historical_successful_actions={v: history(v) for v in ("v330r2", "v331")},
    )
    (OUT / "summary.json").write_text(json.dumps(results, indent=2) + "\n")
