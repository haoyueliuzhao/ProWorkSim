"""Exercise the active closeout contract on archived public versions, without model calls."""

import argparse
from collections import Counter
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_osa_closeout_v271 as audit
from proworksim import software_public_regressions as failures
from proworksim.repository_sources_v054 import tree_manifest
from run_managed_coding import ComparedActor, runtime

OUT = audit.ROOT / "artifacts/osa-closeout-v272"


def public(task):
    rows, specs = audit.rows_and_specs()
    ep = audit.ROOT / rows[task]["episode"]
    world = audit.frozen_world(ep, specs[task])
    results = {}
    scratch = audit.base.RUN / "generation/osa-remaining9-v271/scratch"
    with TemporaryDirectory(dir=scratch, prefix="v272-public-") as temp:
        actor = ComparedActor(specs[task], Path(temp) / "actor")
        try:
            actor.start()
            deadline = runtime.first.M.DispatchDeadline(soft_seconds=650, hard_seconds=700)
            actor.bind_deadline(deadline)
            for step, index in enumerate(([2, 3] if task == audit.SYMPY else [6, 6]), 1):
                request = audit.READ(ep / f"public-test-rpc/test-{index:04d}/request.json")
                who = request["actor_id"]
                actor.world = SimpleNamespace(scheduled_member=who, live_members=lambda: (who,))
                bundle = world._bundle(who, reference=request["source_reference"])[2]
                files, meta = bundle["files"], bundle["entry_metadata"]
                assert tree_manifest(files, meta)["tree_sha256"] == request["tree_sha256"]
                if task == audit.PYLINT and step == 2:
                    path = "tests/checkers/unittest_similar.py"
                    files = {**files, path: audit.change_fixture(files[path])}
                tree = tree_manifest(files, meta)["tree_sha256"]
                reply = actor.test(
                    files=files,
                    entry_metadata=meta,
                    request={
                        **request,
                        "tree_sha256": tree,
                        "call_index": step,
                        "hard_deadline_monotonic": deadline.hard_at,
                        "source_reference": {"object_id": "postrun-public", "version_id": tree},
                    },
                )
                ex = reply["execution"]
                assert ex["command_executed"] and not ex["timed_out"] and not ex["hidden_evaluator"]
                comparison = reply.get("baseline_comparison") or {}
                nodes, errors = failures.case_facts(reply, files)
                event = dict(
                    kind="test",
                    executed=True,
                    public_execution=reply,
                    source_reference=ex["source_reference"],
                )
                journal = failures.journal(
                    event,
                    dict(
                        tree_hash=tree,
                        selection=ex["public_test_selection"],
                        on_baseline_content=False,
                        test_sequence=step,
                        execution_status="PASSED" if ex["returncode"] == 0 else "FAILED",
                    ),
                    files,
                )
                results[str(step)] = dict(
                    candidate_tree=tree,
                    selection=ex["public_test_selection"],
                    counts=ex["counts"],
                    named_cases=len(nodes),
                    named_errors=len(errors),
                    stdout_sha256=ex["stdout_sha256"],
                    error_groups=failures.presentation(failures.summarize(journal["failed"])),
                    original_code_control=comparison.get("test_file_control"),
                    original_stdout_sha256=comparison.get("baseline_stdout"),
                )
                if task == audit.SYMPY:
                    # The native runner can vary between invocations. Verify this actual
                    # pair against its complete public output, not a preferred fail count.
                    actual = {
                        n.replace(".py:", ".py::") for n in audit.sympy_errors(audit.groups(reply))
                    }
                    assert actual == {n for n, v in nodes.items() if v == "error"}
                    assert len(nodes) == sum(
                        ex["counts"][k] for k in ("passed", "failed", "errors")
                    )
                    assert set(comparison["failures"]) == actual
                    results[str(step)]["laplace_observed"] = next(
                        (v for n, v in nodes.items() if n.endswith("::test_laplace")), None
                    )
            if task == audit.SYMPY:
                broad, narrow = (r["error_groups"] for r in results.values())
                assert broad["counts"]["also_on_baseline"] > 0
                assert narrow["counts"] == {"also_on_baseline": 2} and not narrow["open_count"]
                # Original evidence remains distinct from the new executions.
                replies = [
                    audit.READ(ep / f"public-test-rpc/test-{k:04d}/response.json") for k in (1, 2)
                ]
                old, curr = [failures.case_facts(r, files) for r in replies]
                compared = failures.compare(
                    dict(nodes=old[0], errors=old[1]), curr, files, actor.baseline["files"]
                )
                assert Counter(compared.values()) == {"also_on_baseline": 30, "uncompared": 1}
                assert [n for n, c in compared.items() if c == "uncompared"][0].endswith(
                    "::test_laplace"
                )
                results["historical"] = dict(
                    statuses=dict(Counter(compared.values())),
                    independently_unresolved=[n for n, c in compared.items() if c == "uncompared"],
                )
            else:
                red, green = results.values()
                assert red["error_groups"]["counts"] == {"changed_or_new_test": 2}
                assert red["error_groups"]["groups"][0]["failure_stage"] == "exception_in_test_call"
                assert red["original_code_control"]["counts"]["same_observed_failure"] == 2
                assert green["counts"]["passed"] == 19 and green["original_code_control"][
                    "counts"
                ] == {"passes_on_both": 19}
                assert green["original_code_control"]["changed_definitions"] == {
                    "passes_on_both": 2
                }
        finally:
            actor.close()
        cleaned = [audit.READ(f)["owned_actor_removed"] for f in actor.folder.rglob("cleanup.json")]
        assert cleaned and all(cleaned)
    audit.base.save(
        OUT / (task + ".json"),
        dict(task=task, observations=results, cleaned_actors=len(cleaned), model_calls=0),
    )


def workflow(only=None):
    from proworksim import software_assignment_contract as contract
    from proworksim import software_delivery_steps as delivery
    from proworksim.software_context_builder_v230 import compact, object_text

    rows, specs = audit.rows_and_specs()
    tasks = (audit.SKLEARN, audit.SYMPY, audit.PYLINT, audit.XARRAY)
    result = {}
    for task in (only,) if only else tasks:
        row = rows[task]
        ep = audit.ROOT / row["episode"]
        world = audit.frozen_world(ep, specs[task])
        if task in (audit.SYMPY, audit.PYLINT):
            world.restore_evidence()
        ready = world._action_delivery_readiness(audit.A, audit.PROJECT)
        assert ready["final_validation"]["tree_hash"] == row["endpoints"]["code"]["tree"]
        budget = audit.READ(ep / "boundary.json")["team_budget"]["model"]
        rt = object.__new__(contract.Runtime)
        rt.prepared = SimpleNamespace(world=world)
        rt.stopped, rt.work_ended, rt.waiting = {}, {}, {}
        rt.labels = [audit.A, audit.B]
        rt.roles = {m: {"opportunities": 0} for m in rt.labels}
        rt.schedule = SimpleNamespace(choose=lambda active: {"member": next(iter(active))})
        rt.sync_members = lambda: None
        rt.team_budget = SimpleNamespace(snapshot=lambda: budget)
        if task == audit.XARRAY:
            assert ready["terminal"] and not delivery.closing_sequence(ready)
            result[task] = dict(
                terminal=ready["state"], new_actions=[], tree=ready["final_validation"]["tree_hash"]
            )
        elif task in (audit.SYMPY, audit.PYLINT):
            groups = ready["final_validation"]["public_failure_summary"]
            assert not ready["ready_to_submit"] and not ready["final_validation"].get(
                "exact_final_test"
            )
            if task == audit.SYMPY:
                assert not rt.should_offer_finish_review(audit.B)
                assert groups["counts"] == {"also_on_baseline": 30, "uncompared": 1}, groups[
                    "counts"
                ]
            else:
                assert groups["counts"] == {"changed_or_new_test": 2}
            assert rt.should_offer_finish_review(audit.A)
            window = rt.delivery_window(budget)
            assert window and window[0] == audit.A
            result[task] = dict(
                archived_remaining_tokens=budget["available_tokens"],
                closing_estimate=window[1],
                peer_finish_review=rt.should_offer_finish_review(audit.B),
                restored_failure_groups=groups["counts"],
                exact_final_test=ready["final_validation"].get("exact_final_test"),
            )
        else:
            before = ready["final_validation"]["tree_hash"]
            patch = world._patch("patch-2")
            assert not world._review_scopes(audit.B, patch) and delivery.needs_address(
                world, patch, audit.B
            )
            assert rt.should_offer_finish_review(audit.B)
            scope_denied = audit.probe_action(
                world,
                audit.B,
                "org_review_patch",
                dict(patch_id="patch-2", decision="accept", reason="control before formal handoff"),
                0,
            )
            assert scope_denied.get("rejected")
            plan = delivery.closing_sequence(ready)
            assert [s["tool"] for s in plan] == [
                "handoff_patch",
                "org_review_patch",
                "submit_integration",
            ], plan
            bounds = delivery.request_bounds(budget)
            reserve = delivery.reserved_tokens(plan, bounds)
            assert set(rt.labels) <= bounds.keys()
            # Hypothetical still-feasible and high balances on this exact frozen work state.
            # The original run ended too late. No allocation is added to its real ledger.
            old = budget["available_tokens"]
            budget["available_tokens"] = 5_000_000
            assert rt.delivery_window(budget) is None
            budget["available_tokens"] = reserve + 1
            assert rt.strategy_allowance() == 1
            steps = []
            world.presenting_material = {}
            # Ending current work does not remove the live reviewer from the native registry.
            rt.work_ended[audit.B] = {"reason": "previous work complete"}
            world.runtime_availability = lambda members=tuple(rt.labels), ended=rt.work_ended: {
                m: dict(
                    status="ready",
                    remaining_decisions=10,
                    waiting=m in ended,
                    can_receive_work=True,
                    current_work_ended=m in ended,
                )
                for m in members
            }
            for i, expected in enumerate(
                ("handoff_patch", "org_review_patch", "submit_integration"), 1
            ):
                ready = world._action_delivery_readiness(audit.A, audit.PROJECT)
                step = ready["next_actions"][0]
                assert step["tool"] == expected and rt.select_next()["member"] == step["actor"], (
                    step
                )
                # Use the same final tool filter and notice builder as the current worker wire.
                catalog = contract.Profile(True).wire_tools()
                wire = {
                    "tools": catalog,
                    "messages": [
                        {
                            "role": "user",
                            "content": compact({"observation": {"delivery_readiness": ready}}),
                        }
                    ],
                }
                shown, meta = contract.worker_view(
                    wire, step["actor"], "worker", world.control()["version"], (), world, rt
                )
                packet = object_text(shown["messages"][meta["snapshots"][-1]["index"]]["content"])
                assert packet["delivery_action"]["tool"] == expected
                schema = next(
                    t["function"]["parameters"]
                    for t in shown["tools"]
                    if t["function"]["name"] == expected
                )
                if expected == "handoff_patch":
                    assert audit.B in schema["properties"]["to_member"]["enum"]
                elif expected == "submit_integration":
                    assert (
                        ready["ready_to_submit"]
                        and not ready["gaps"]
                        and ready["on_explicit_submission"] == ["pin_tested_final_tree"]
                    )
                args = dict(step["arguments"])
                if expected == "org_review_patch":
                    assert args["patch_id"] in schema["properties"]["patch_id"]["enum"]
                    assert (
                        step["existing_test"]
                        and step["test_passed"]
                        and world._review_scopes(audit.B, patch)
                    )
                    args.update(
                        decision="accept",
                        reason="Scripted independent decision using the recorded exact-tree public execution.",
                    )
                observed = audit.probe_action(world, step["actor"], expected, args, i)
                assert "rejected" not in observed, observed
                if expected == "handoff_patch":
                    assert any(
                        e["sequence"] == observed["handoff_sequence"]
                        for e in world.reachable_events(audit.B, observed["handoff_sequence"] - 1)
                    )
                    rt.work_ended.clear()
                steps.append(dict(action=step, receipt=observed))
                budget["available_tokens"] -= bounds[step["actor"]]
            assert (
                steps[-1]["receipt"]["delivery_id"]
                and world._tree_hash(audit.A, world.org_current_identity(audit.A)) == before
            )
            result[task] = dict(
                archived_remaining_tokens=old,
                authorization_before=scope_denied["rejected"],
                closing_estimate=reserve,
                observed_request_bounds=bounds,
                scheduled_and_presented=steps,
                tree=before,
            )
        del world, rt
        print("Verified", task, flush=True)
    if only:
        previous = (
            audit.READ(OUT / "workflow.json")["controls"]
            if (OUT / "workflow.json").is_file()
            else {}
        )
        result = {**previous, **result}
    audit.base.save(
        OUT / "workflow.json", dict(controls=result, model_calls=0, archived_scores_modified=False)
    )


def sdk():
    import check_membership_v247 as fixture
    from proworksim import software_assignment_contract as contract
    from proworksim import software_assignment_policy as policy
    from proworksim import software_delivery_steps as delivery
    from proworksim.software_osa_events_v264 import Events
    from proworksim.software_fixed_organization_clone_v131 import clone_function
    from run_managed_coding import Observer

    def scene(w, rt, out):
        w.freeze_worker_graph()
        observer = Observer(None, "coverage", "O2")
        observer.attach(
            w,
            rt,
            dict(
                stratum="normal",
                requirements=[dict(id="behavior", exact_public_quote="assert value == 2")],
            ),
            out,
            runtime.first.Signals(),
            dict(
                instance_id="fixture", base_commit="fixture", problem_statement="assert value == 2"
            ),
        )
        assert rt.should_offer_finish_review(audit.A)
        assert not rt.should_offer_finish_review(audit.B)

        class PeerFinished(Exception):
            pass

        seen_request = []

        def observe(status):
            if status["worker_id"] == audit.B:
                assert (
                    status["status"] == "completed"
                    and audit.B in rt.work_ended
                    and audit.B not in rt.stopped
                ), status
                assert rt.policies[audit.B]._v117_pending_finish_review is None
                raise PeerFinished
            trigger = Events().observe(rt.opportunities, status)
            if trigger:
                project = policy.packet(
                    policy.public_state(w, rt, observer.fold(trigger), "O-DYNAMIC")
                )["project"]
                assert "test_relevance" in project
                seen_request.append(trigger["task"])
            assert rt.opportunities <= 3

        try:
            runtime.first.M.native.run_fragment(rt.prepared, rt, on_opportunity=observe)
        except PeerFinished:
            assert seen_request == ["work_root"]
            return dict(
                explicit_peer_finish="completed",
                peer_finish_review_pending=False,
                current_work_ended=True,
                team_terminal=bool(w.protocol()["terminal"]),
                signer_retains_review=True,
                strategy_packet_generated_for=seen_request,
            )
        raise AssertionError("Peer did not receive its scripted opportunity")

    def scripted(member, wire):
        if member == audit.B:
            return "staff_done", dict(reason="I have no outstanding work or requested review.")
        return "send_message", dict(
            recipient="organization_strategy",
            task_id="work_root",
            organization_request=dict(
                blocker="The required behavior needs a public check.",
                needed_change="Assess whether independent verification helps.",
                expected_product="A version-bound public check.",
            ),
        )

    exercise = clone_function(fixture.exercise, {**vars(fixture), "install": contract.install})
    with TemporaryDirectory(prefix="v272-sdk-") as tmp:
        observed = exercise(
            Path(tmp),
            graph_control=scene,
            scripted_action=scripted,
            execution_factory=contract.Execution,
        )
    # A current adverse review sends work back to its owner. Do not budget a second
    # approval on the same patch as if the reviewer had agreed.
    patch = dict(author=audit.A, patch_id="patch-1")
    revised = SimpleNamespace(
        _completion_current=lambda task: True,
        _patch=lambda pid: patch,
        _artifact_current=lambda p: True,
        _review_for_completion=lambda t: dict(
            patch_id="patch-1", decision="request_changes", review_id="review-1"
        ),
    )
    package = dict(
        task_id="work_root",
        owner=audit.A,
        completion=dict(kind="code", patch_id="patch-1"),
        missing=["independent_current_review"],
    )
    route = delivery.review_route(revised, package, {audit.A, audit.B})
    assert [s["tool"] for s in route] == ["reopen_work"]
    assert delivery.closing_sequence(dict(review_routes=[route])) == []
    observed["revision_requested"] = route[0]["tool"]
    audit.base.save(
        OUT / "sdk.json", dict(transport="local scripted OpenHands SDK", paid_calls=0, **observed)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("control", choices=["pylint", "sympy", "workflow", "sdk"])
    parser.add_argument(
        "--task",
        choices=[audit.SKLEARN, audit.SYMPY, audit.PYLINT, audit.XARRAY],
        help="Only replay this archived workflow",
    )
    args = parser.parse_args()
    if args.control == "workflow":
        workflow(args.task)
    elif args.control == "sdk":
        sdk()
    else:
        public({"pylint": audit.PYLINT, "sympy": audit.SYMPY}[args.control])
