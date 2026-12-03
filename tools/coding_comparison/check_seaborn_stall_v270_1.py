"""Replay v270's recorded worker actions and active assignments against the revised stall observer."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proworksim.software_osa_events_v264 import Events
from run_seaborn_v270 import ART, ROOT, base


def check_windows():
    observer = Events()
    step = 0
    signals = []

    def act(member, operation, order="A", producer="reviewer"):
        nonlocal step
        step += 1
        result = {"executed": True} if operation == "run_tests" else {}
        outcome = {
            "worker_id": member,
            "decision": {"action": operation},
            "response": {"ok": True, "command_id": str(step), "result": result},
        }
        work = {"unmet_order": {"key": order, "step": 0, "producer": producer, "source": step}}
        event = observer.observe(step, outcome, work)
        if event:
            signals.append([step, event["order"], event["producer_turns"]])

    for _ in range(6):
        act("reviewer", "read_file")
        act("owner", "replace_file")
    act("reviewer", "read_file")
    act("reviewer", "run_tests")
    for _ in range(6):
        act("reviewer", "read_file")
    for _ in range(6):
        act("reviewer", "read_file", order="B")
    assert signals == [[11, "A", 6], [20, "A", 6], [26, "B", 6]], signals
    return signals


def replay(row):
    ep = ROOT / row["episode"]
    boundary = ep / "boundary.json"
    outcomes = base.read(boundary)["outcomes"]
    assignments = {r["assignment_id"]: r for r in base.read(ROOT / row["orders_file"])}
    assert row["products"]["formed"] == 0 and all(not a["artifacts"] for a in assignments.values())
    decisions = {}
    graphs = {}
    for f in sorted((ep / "decisions").glob("*/state.json")):
        s = base.read(f)
        graph = s["organization_graph"]
        graphs[graph["version"]] = graph
        decisions[int(f.parent.name)] = (
            s["project_graph"],
            base.read(f.with_name("decision.json")),
            base.read(f.with_name("phase-usage.json")),
        )
    first = decisions[min(decisions)]
    graph = graphs[first[1]["version_before"]]
    source = first[0]["candidate_validation"]["source_reference"]
    observations = []
    active = None
    gate = Events()
    for step, outcome in enumerate(outcomes, 1):
        actor = outcome["worker_id"]
        value = ((outcome.get("response") or {}).get("result") or {}).get("source_reference") or {}
        if value.get("object_id") == source["object_id"]:
            source = value
        work = {
            "observe_authority": True,
            "source": source,
            "graph_version": graph["version"],
            "owned_packages": [k for k, w in graph["work"].items() if w["owner"] == actor],
            "task": "work_root",
            "unmet_order": dict(active, source=source) if active else None,
        }
        event = gate.observe(step, outcome, work)
        if event:
            observations.append((step, event["type"]))
        if step in decisions:
            project, decision, _ = decisions[step]
            assert source == project["candidate_validation"]["source_reference"]
            assert graph["version"] == decision["version_before"]
            if decision["status"] == "CHANGE":
                key = decision["key"]
                graph = graphs[decision["version_after"]]
                active = {"key": key, "step": step, "producer": assignments[key]["producer_id"]}
    recorded = [(n, p["trigger"]["type"]) for n, (p, _, _) in decisions.items()]
    legacy_stalls = [n for n, kind in recorded if kind == "stalled"]
    kept = [n for n, kind in observations if kind == "stalled"]
    removed = sorted(set(legacy_stalls) - set(kept))
    assert kept == [17, 50] and removed == [51, 55, 65, 69, 72, 74, 77]
    assert observations == [(n, kind) for n, kind in recorded if n not in removed]
    removed_phases = [p for n in removed for p in decisions[n][2]]
    return {
        "mode": "v270.1 offline replay with the observed worker actions, organization changes and schedule fixed",
        "task": row["task"],
        "locked_candidate_tree": row["endpoints"]["code"]["tree"],
        "boundary_sha256": base.digest(boundary),
        "ledger_sha256": base.digest(ROOT / row["orders_file"]),
        "worker_opportunities": len(outcomes),
        "archived_decisions": len(decisions),
        "recorded_stall_steps": legacy_stalls,
        "retained_stall_steps": kept,
        "duplicate_stall_steps": removed,
        "other_triggers_reproduced": [[n, k] for n, k in recorded if k != "stalled"],
        "actual_strategy_calls_at_duplicate_steps": len(removed_phases),
        "actual_strategy_tokens_at_duplicate_steps": sum(
            p["usage"]["total_tokens"] for p in removed_phases
        ),
        "synthetic_stall_steps_order_and_producer_turns": check_windows(),
        "additional_model_calls": 0,
        "official_score_changes": 0,
    }


if __name__ == "__main__":
    (row,) = base.read(ART / "results.json")["rows"]
    base.save(ART / "stall-followup.json", replay(row))
