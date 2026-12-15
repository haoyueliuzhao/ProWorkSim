"""Re-evaluate v323 public handoff facts without reconstructing conversations or scores."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_local_v321 import ROOT, RUN, read
from proworksim import software_team_v324 as team


def continuity():
    """Replay the duty window only, using public action kinds and actors, never file contents."""
    task = "astropy__astropy-14508"
    episode = RUN / "generation/osa-local-v323/Q-D" / task / "episode"
    first = read(episode / "decisions/0059/decision.json")
    later = read(episode / "decisions/0061/decision.json")
    state = read(episode / "decisions/0061/state.json")
    trigger = state["project_graph"]["trigger"]
    graph = state["organization_graph"]
    gates = {
        r["step"]: r for r in map(json.loads, (episode / "gate.jsonl").read_text().splitlines())
    }
    receipts = read(episode / "boundary.json")["outcomes"]
    check = team.Fit()
    check.budget(state["resources"]["available_tokens"], team.BOUND)
    check.feedback({}, first)
    actions = []
    for step in (60, 61):
        gate = gates[step]
        assert gate["version"] == graph["version"] == first["version_after"]
        assert not gate["observation"] and not gate["event"] and gate["ok"]
        source = receipts[step - 1]
        actor = source["worker_id"]
        actions.append([step, actor, gate["action"]])
        out = dict(
            worker_id=actor, decision=dict(action=gate["action"]), response=dict(ok=gate["ok"])
        )
        facts = check.update(
            graph,
            step,
            out,
            None,
            None,
            trigger["workload"]["pending"],
            trigger["workload"]["findings"],
        )
    assert actions == [[60, "member_002", "read_file"], [61, "member_003", "staff_done"]]
    assert not trigger["public_signal"] and not trigger["workload"]["blocked"]
    assert facts["awaiting_delivery_feedback"][0]["role"] == "independent_test_designer"
    assert not team.replaces_pending(later["completed"], state)
    trigger["awaiting_delivery_feedback"] = facts["awaiting_delivery_feedback"]
    assert team.replaces_pending(later["completed"], state)
    assert not team.replaces_pending([dict(operation="TURN", member="member_003")], state)
    return dict(
        task=task,
        scope="Duty continuity check only. Historical action kinds, receipts and public graph, no model or trigger-rate simulation.",
        assigned_step=59,
        actions=actions,
        outstanding=trigger["awaiting_delivery_feedback"],
        deferred_step=61,
        deferred_role=later["completed"][0]["role"],
        unrelated_turn_allowed=True,
    )


def check():
    rows = read(ROOT / "artifacts/local-v323/audit.json")["records"]
    record = next(r for r in rows if r["arm"] == "D" and r["task"] == "pytest-dev__pytest-8399")
    events = {e["step"]: e for e in record["path"]}
    episode = RUN / "generation/osa-local-v323/Q-D" / record["task"] / "episode"
    state = read(episode / "decisions/0031/state.json")
    original = read(episode / "decisions/0031/decision.json")
    actor = events[27]["actor"]
    assert events[27]["ok"] and events[30]["actor"] == actor
    assert (
        events[30]["error"] == "unknown_published_patch" and not events[30]["org_status_available"]
    )
    assert events[33]["empty_warning"] and not events[33]["available"]
    version = events[27]["version"]["version_id"]
    start = team.next_progress(
        {}, version=version, changed=True, published=False, tool=events[27]["tool"], failure=None
    )
    retry = team.next_progress(
        start,
        version=version,
        changed=True,
        published=False,
        tool=events[30]["tool"],
        failure=events[30]["error"],
    )
    active = {m for m, status in state["organization_graph"]["members"].items() if status == "live"}
    proposed = team.eligible_turn(state["resources"], active, {actor: retry})
    assert proposed == actor
    strategy = team.Strategy(True)
    world = SimpleNamespace(organization_active_members=lambda: active)
    world.handoff_runtime = SimpleNamespace(
        prepared=SimpleNamespace(world=world),
        progress=lambda: {actor: retry},
        stopped={},
        work_ended=set(),
        protected=lambda: proposed,
    )
    strategy.world = world
    sent = []

    def scripted(wire, phase):
        body = json.loads(wire["messages"][-1]["content"])
        sent.append(body["handoff_status"])
        assert body["handoff_status"]["protected_next"] == actor
        # A deterministic reply exercises KEEP silence. It does not predict what OSA would select.
        return dict(
            choices=[
                dict(
                    finish_reason="tool_calls",
                    message=dict(
                        tool_calls=[
                            dict(
                                function=dict(
                                    name="organization",
                                    arguments=json.dumps(
                                        dict(
                                            choice="KEEP", gap="adequate", review="handoff outcome"
                                        )
                                    ),
                                )
                            )
                        ]
                    ),
                )
            ]
        )

    decision, trace = strategy.assess(state, scripted)
    assert decision["choice"] == "KEEP" and len(sent) == 1
    return dict(
        scope="One-step replay of public state only. Scripted OSA reply, no new score, no model inference.",
        task=record["task"],
        first_draft=events[27]["step"],
        old_rejection=events[30]["error"],
        old_next_priority=[o["member"] for o in original["completed"] if o["operation"] == "TURN"],
        old_submission_step=33,
        osa_visible=sent[0],
        protected_member=proposed,
        deferred=len(trace[0]["deferred_for_handoff"]),
        menu_size=len(trace[0]["menu"]["available"]),
    )


if __name__ == "__main__":
    result = check()
    result["continuity"] = continuity()
    (ROOT / "artifacts/local-v324/replay.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
