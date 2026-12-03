"""Check the reported breakpoints on v268 records and a local two-member SDK session."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from jsonschema import Draft202012Validator
import check_osa_coordination_v268 as fixture
from run_osa_gap2_v269 import ART, IDS, base, prior
from proworksim import (
    software_assignment_contract as contract,
    software_assignment_policy as policy,
)
from proworksim import software_peer_findings as findings, software_work_scope as scope
from proworksim import software_work_test_evidence as checks
from proworksim.software_public_test_history import named_outcome_comparison
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.storage import Store

A, B = fixture.A, fixture.B
read = base.read


def state_at(ep, step):
    folder = ep / "decisions" / f"{step:04d}"
    return read(folder / "state.json"), read(folder / "assessment.json")


def replay(task, ep):
    world = object.__new__(contract.World)
    world.store = Store(ep / "prepared/world")
    world.state = world.store.load()
    world.bundle_cache = BundleCache()
    world.review_risks = []
    world.restore_evidence()  # All historical state changes stay in memory.
    outcomes = read(ep / "boundary.json")["outcomes"]
    events = world.state["software_events"]
    mandatory = []
    for step in [24, 26, 51] if task == IDS[0] else [6]:
        s, trace = state_at(ep, step)
        draft = trace[0]["reply"]
        assert not Draft202012Validator(policy.schema(s)).is_valid(draft)
        repaired = {
            **draft,
            **next(row["reply"] for row in trace if row["phase"] == "targeted_repair"),
        }
        canonical = policy.bind_decision(s, repaired)
        assert Draft202012Validator(policy.schema(s)).is_valid(canonical)
        policy.compile_choice(s, canonical)
        mandatory.append(step)
    if task == IDS[0]:
        exact, fields, signatures = {}, {}, {}
        for step in (24, 26):
            s, trace = state_at(ep, step)
            packet = policy.packet(s)
            choice = trace[0]["reply"]["choice"]
            assert packet["final_test_access_by_producer"][B]["can_test_in_own_workspace"]
            tree = s["project_graph"]["candidate_validation"]["tree_hash"]
            policy.usable(
                s,
                s["candidates"][choice],
                {"kind": "validation", "source": tree, "first_tool": "run_tests"},
            )
            exact[step] = tree
        for step in (9, 24):
            s, trace = state_at(ep, step)
            critic = next(x["reply"] for x in trace if x["phase"] == "critic")
            spec = policy.critic_wire(s, trace[0]["reply"])["tools"][0]["function"]["parameters"]
            Draft202012Validator(spec).validate(critic)
            fields[step] = [policy.finding_field(x["field"]) for x in critic["findings"]]
        for step in (66, 70, 84):
            s, _ = state_at(ep, step)
            pair = named_outcome_comparison(events, s["project_graph"]["trigger"])
            signatures[step] = pair["error_comparison"]
        assert signatures == {
            66: "different_observed_errors",
            70: "same_observed_error",
            84: "different_observed_errors",
        }
        s, _ = state_at(ep, 84)
        final = s["project_graph"]["candidate_validation"]
        assert not policy.workspace_contains(
            s["execution_access"][B], final, contract.source_key(final["source_reference"])
        )
        tests = world.audit_state()["tests"]
        # Neither of the final two public calls had happened when step 83 was scheduled.
        for k in list(tests):
            if int(k) >= outcomes[82]["response"]["result"]["report_event"]["sequence"]:
                del tests[k]
        rt = object.__new__(contract.Runtime)
        rt.prepared = SimpleNamespace(world=world)
        rt.stopped, rt.work_ended = {}, {}
        rt.roles = {A: {"opportunities": 42}}
        rt.sync_members = lambda: None
        audit = read(prior.ART / "failure-trajectory-audit.json")["cases"][0]["ending"]
        before = (
            audit["tokens_left"] + sum(audit["step83"].values()) + sum(audit["step84"].values())
        )
        rt.team_budget = SimpleNamespace(
            snapshot=lambda: dict(
                available_tokens=before, remaining_attempts=20, remaining_decisions=20
            )
        )
        key = rt.closing_tree()
        assert key and key[0] == final["tree_hash"] and rt.strategy_allowance() < before
        return dict(
            draft_schema_rejects_incomplete_change=mandatory,
            exact_scope_test_access=exact,
            normalized_critic_fields=fields,
            failure_signatures=signatures,
            step83_signer_priority=key,
            available_before_step83=before,
            remaining_strategy_allowance=rt.strategy_allowance(),
        )
    receivers = {}
    for step in (6, 15):
        s, trace = state_at(ep, step)
        draft = {
            **trace[0]["reply"],
            **next(r["reply"] for r in trace if r["phase"] == "targeted_repair"),
        }
        fixed = policy.bind_decision(s, draft)
        assert fixed["product"]["receiver"] != draft["product"]["receiver"]
        policy.compile_choice(s, fixed)
        receivers[step] = fixed["product"]["receiver"]
    requested = outcomes[27]["response"]["result"]["strategy_request"]
    worker, paths = scope.file_request(world, requested)
    assert worker == B and len(paths) == 5
    seq = outcomes[41]["response"]["result"]["message_sequence"]
    note = world.audit_state()["peer_findings"][str(seq)]
    assert "django/db/backends/sqlite3/base.py" in note["reported_paths"]
    final_tree = state_at(ep, 60)[0]["project_graph"]["candidate_validation"]["tree_hash"]
    paired = checks.baseline_comparisons(list(world.audit_state()["tests"].values()), final_tree)
    assert [(v["baseline_test"], v["candidate_test"]) for v in paired] == [(38, 47)]
    assert contract.notices.work_access(world, A)["completed_owned"] == ["work_root"]
    return dict(
        draft_schema_rejects_incomplete_change=mandatory,
        canonical_receivers=receivers,
        inferred_paths=paths,
        restored_report=note,
        baseline_comparisons=paired,
        final_package_guidance=contract.notices.work_access(world, A),
    )


def sdk(folder):
    queue = {}

    def scripted(actor, wire):
        return queue.pop(actor, ("list_files", {}))

    def scene(w, rt, out):
        w.freeze_worker_graph()
        observer = fixture.managed.Observer(None, "coverage", "O2")
        observer.attach(
            w,
            rt,
            dict(
                stratum="normal",
                requirements=[dict(id="behavior", exact_public_quote="assert value == 2")],
            ),
            out,
            fixture.managed.runtime.first.Signals(),
            dict(
                instance_id="fixture", base_commit="fixture", problem_statement="assert value == 2"
            ),
        )

        def step(actor, tool, **args):
            queue[actor] = tool, args
            for _ in range(12):
                rt.select_next()
                o = rt.step()
                if o["worker_id"] == actor:
                    assert o["decision"]["action"] == tool and o["response"]["ok"], o.get(
                        "response"
                    )
                    return o["response"]["result"], o
            raise AssertionError(actor)

        concern, _ = step(
            B,
            "send_message",
            task_id="root_goal",
            recipient=A,
            body="The baseline test is green, but sample.py still gives the old value.",
            finding="Check the public value before and after the proposed change.",
        )
        seq = concern["message_sequence"]
        assert concern["public_finding"]["sequence"] == seq
        request, action = step(
            B,
            "send_message",
            recipient=contract.core.OSA,
            task_id="work_root",
            organization_request=dict(
                blocker="No writable work",
                needed_change="Grant me a file scope for sample.py",
                expected_product="A tested patch",
            ),
        )
        assert request["strategy_request"]["file_scope"]["paths"] == ["sample.py"]
        state = policy.public_state(
            w, rt, observer.fold(fixture.Events().observe(4, action)), "O-DYNAMIC"
        )
        packet = json.loads(policy.wire(state)["messages"][-1]["content"])
        assert seq in [r["sequence"] for r in packet["project"]["peer_findings"]["open"]]
        key = next(
            k
            for k, c in state["candidates"].items()
            if c["operations"][0]["operation"] == "SCOPE_WORK"
        )
        d = fixture.decision("Write the requested change", key)
        del d["product"]["receiver"]
        assert policy.apply(w, rt, state, d)["status"] == "CHANGE"
        step(B, "replace_file", path="sample.py", old="value = 1", new="value = 2")
        reply, _ = step(
            A,
            "send_message",
            recipient=B,
            task_id="root_goal",
            body="I will use another public check.",
            finding_response=dict(
                sequence=seq,
                disposition="declined",
                reason="Different public input is appropriate.",
            ),
        )
        assert reply["finding_response"]["status"] == "declined"
        assert seq not in [r["sequence"] for r in findings.view(w)["open"]]
        return dict(
            finding_seen_in_osa_wire=seq,
            response=reply["finding_response"],
            file_scope_activated=True,
            partner_edited_assigned_file=True,
            resolved_receiver=A,
        )

    return clone_function(
        fixture.fixture.exercise, {**vars(fixture.fixture), "install": contract.install}
    )(folder, graph_control=scene, scripted_action=scripted, execution_factory=contract.Execution)


if __name__ == "__main__":
    ART.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=prior.GEN / "scratch") as tmp:
        result = sdk(Path(tmp))
    history = {
        r["task"]: replay(r["task"], base.ROOT / r["episode"])
        for r in read(prior.ART / "results.json")["rows"]
        if r["task"] in IDS
    }
    base.save(
        ART / "replay-controls.json",
        dict(sdk=result, archived_state_replays=history, external_model_calls=0),
    )
