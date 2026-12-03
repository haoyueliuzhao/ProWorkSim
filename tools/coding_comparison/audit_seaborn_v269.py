"""Read-only Seaborn-3069 postmortem. Public diagnostic overlays exist only in the audit actor."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from audit_gap3_trajectories_v267 import A, B, read, receipt, transactions, message_contains
from jsonschema import Draft202012Validator
from probe_osa_gap2_v268 import PLOT_TEST, SEA
from run_managed_coding import Actor, runtime
from run_osa_gap2_v269 import ART, GEN, ROOT, PROTOCOL, base, prior
from proworksim.repository_sources_v054 import tree_manifest
from proworksim import software_assignment_policy as policy, software_work_scope as scope
from proworksim.software_assignment_contract import World
from proworksim.software_graph_controller_v228 import PROJECT
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.software_osa_events_v264 import Events
from proworksim.software_public_test_history import failure_details, root_pytest_nodes
from proworksim.storage import Store
from proworksim.tool_outcomes import ToolRejection

AUDIT = ART / "seaborn-audit"
CASE = next(r for r in read(ART / "results.json")["rows"] if r["task"] == SEA)
EP = ROOT / CASE["episode"]
SPEC = next(r for r in read(PROTOCOL)["rows"] if r["instance_id"] == SEA)


class ArchivedStore(Store):
    def save(self, state):
        raise RuntimeError("An audit cannot save into the archived episode")


def readonly_world():
    w = object.__new__(World)
    w.store = ArchivedStore(EP / "prepared/world")
    w.state = w.store.load()
    w.bundle_cache = BundleCache()
    w.review_risks = []
    return w


def public_observation(reply):
    ex = reply["execution"]
    if (
        not ex["command_executed"]
        or ex["timed_out"]
        or ex["hidden_evaluator"]
        or ex["test_evidence"]["partial"]
    ):
        raise ValueError("Incomplete public execution")
    event = {
        "kind": "test",
        "executed": True,
        "source_reference": ex["source_reference"],
        "public_execution": reply,
    }
    nodes = root_pytest_nodes(event)
    sigs = {k: v["detail"] for k, v in failure_details(event, nodes).items()}
    if len(nodes) != ex["counts"]["passed"] + ex["counts"]["failed"] or set(sigs) != {
        k for k, outcome in nodes.items() if outcome == "failed"
    }:
        raise ValueError(
            "Not every ordinary case and failure can be matched to the root pytest journal"
        )
    summary = dict(
        counts=ex["counts"],
        selection=ex["public_test_selection"],
        argv=ex["argv"],
        tree=ex["input_tree_sha256"],
        stdout=ex["stdout_sha256"],
        root_journal=ex["test_evidence"]["evidence_sha256"],
        case_count=len(nodes),
        named_outcomes_sha256=sha256(json.dumps(nodes, sort_keys=True).encode()).hexdigest(),
        failure_signatures=dict(Counter(sigs.values())),
        observer=ex["test_evidence"]["observer_sha256"],
    )
    return summary, nodes, sigs


def public_controls():
    rpc = EP / "public-test-rpc/test-0001"
    template = read(rpc / "request.json")
    actual, original_nodes, original_errors = public_observation(read(rpc / "response.json"))
    baseline = read(EP / "actor/initial-tree.json")
    world = readonly_world()
    final = CASE["endpoints"]["code"]
    candidate = world._bundle(A, reference=final["source_reference"])[2]
    if (
        actual["tree"] != final["tree"]
        or tree_manifest(candidate["files"], candidate["entry_metadata"])["tree_sha256"]
        != actual["tree"]
    ):
        raise ValueError("The broad failure is not on the locked candidate")
    plot = "seaborn/_core/plot.py"
    old, new = 'zip("xy", sub["xy"])', 'zip("xy", (sub["x"], sub["y"]))'
    if (
        candidate["files"][plot].count(old) != 1
        or "axis_key = sub[axis]" not in baseline["files"][plot]
    ):
        raise ValueError("The intended one-expression control is not unique")
    edited = dict(candidate["files"])
    edited[plot] = edited[plot].replace(old, new)
    meta = candidate["entry_metadata"]
    probe = "tests/_core/test_audit_nominal_behavior.py"
    frozen = next(v for v in read(ART / "public-behavior.json")["results"] if v["task"] == SEA)
    if sha256(PLOT_TEST.encode()).hexdigest() != frozen["probe_sha256"] or probe in edited:
        raise ValueError("Different public diagnostic")
    inputs = [
        (
            "original_repository",
            baseline["files"],
            baseline["entry_metadata"],
            template["public_test_selection"],
        ),
        ("changed_lookup_only", edited, meta, template["public_test_selection"]),
        (
            "changed_lookup_public_behaviors",
            {**edited, probe: PLOT_TEST},
            {**meta, probe: {"kind": "file", "encoding": "utf-8", "mode": "100644"}},
            frozen["selection"],
        ),
    ]
    results, outcomes, errors = {"locked_observed": actual}, {}, {}
    with TemporaryDirectory(dir=GEN / "scratch", prefix="seaborn-audit-") as tmp:
        folder = Path(tmp) / "actor"
        actor = Actor(SPEC, folder)
        try:
            actor.start()
            deadline = runtime.first.M.DispatchDeadline(soft_seconds=540, hard_seconds=600)
            actor.bind_deadline(deadline)
            actor.world = SimpleNamespace(scheduled_member=A, live_members=lambda: (A,))
            for n, (label, files, metadata, selection) in enumerate(inputs, 1):
                tree = tree_manifest(files, metadata)["tree_sha256"]
                req = {
                    **template,
                    "actor_id": A,
                    "call_index": n,
                    "source_reference": {"object_id": "public-audit-overlay", "version_id": label},
                    "public_test_selection": selection,
                    "tree_sha256": tree,
                    "hard_deadline_monotonic": deadline.hard_at,
                }
                result, nodes, detail = public_observation(
                    actor.test(files=files, entry_metadata=metadata, request=req)
                )
                if (
                    result["observer"] != actual["observer"]
                    or result["tree"] != tree
                    or label == "original_repository"
                    and tree != baseline["tree"]["tree_sha256"]
                ):
                    raise ValueError(
                        "Public run lost its binding to the expected tree or test observer"
                    )
                results[label], outcomes[label], errors[label] = result, nodes, detail
        finally:
            actor.close()
        cleaned = read(folder / "cleanup.json")["owned_actor_removed"]
    reference = outcomes["original_repository"]
    after = outcomes["changed_lookup_only"]
    if not (reference.keys() == original_nodes.keys() == after.keys()):
        raise ValueError("Broad comparison requires the same named test cases")
    new_fail = sorted(
        k for k, v in reference.items() if v == "passed" and original_nodes[k] == "failed"
    )
    shared_fail = sorted(k for k, v in reference.items() if v == original_nodes[k] == "failed")
    return dict(
        model_calls=0,
        formal_score_changed=False,
        cleaned=cleaned,
        instance=SEA,
        image=SPEC["image_name"],
        base_commit=SPEC["base_commit"],
        original_rpc=receipt(rpc / "response.json"),
        clause_in_temporary_copy=dict(path=plot, before=old, after=new),
        tests=results,
        newly_failed_nodes=new_fail,
        new_failure_detail_counts=dict(Counter(original_errors[k] for k in new_fail)),
        new_failures_passing_after_single_expression=sum(after[k] == "passed" for k in new_fail),
        common_failed_count=len(shared_fail),
        identical_common_error_count=sum(
            original_errors[k] == errors["original_repository"][k] for k in shared_fail
        ),
        changed_lookup_matches_all_baseline_outcomes=after == reference,
        changed_lookup_matches_all_baseline_failure_details=errors["changed_lookup_only"]
        == errors["original_repository"],
        behavior_control_sha256=frozen["probe_sha256"],
        changed_lookup_behavior_outcomes=outcomes["changed_lookup_public_behaviors"],
    )


def visibility(outcomes, workers, strategies, world):
    native = outcomes[61]["response"]["result"]
    rid = native["report_id"]
    report = world._software()["test_reports"][rid]
    groups = world.audit_state()["tests"][str(native["report_event"]["sequence"])]["named_failures"]
    later = {step: r for step, r in workers.items() if step > 62}
    later_osa = [
        (n, ph, r) for n, frames in sorted(strategies.items()) if n > 62 for ph, r in frames.items()
    ]

    def mentions(wire, term):
        # Search the entire message history, including the member's previous replies.
        return term.casefold() in json.dumps(wire["messages"], ensure_ascii=False).casefold()

    terms = ["KeyError", "OptionError", "still_failing_public_cases"]
    worker_stats = {
        who: dict(
            requests=sum(r["who"] == who for r in later.values()),
            mentions={
                term: sorted(
                    n for n, r in later.items() if r["who"] == who and mentions(r["wire"], term)
                )
                for term in terms
            },
        )
        for who in (A, B)
    }
    osa_stats = dict(
        requests=len(later_osa),
        drafts=sum(ph == "draft" for _, ph, _ in later_osa),
        mentions={term: sum(mentions(r["wire"], term) for _, _, r in later_osa) for term in terms},
    )
    key_error = "KeyError: 'xy'"
    first_page = next(page for page in report["pages"] if key_error in page["text"])
    world._operation_context = {"operation_id": "temporary-audit-page-read"}
    access = []
    for actor, report_id in ((B, "61"), (B, rid), (A, rid)):
        try:
            page = world._action_read_test_result(actor, PROJECT, report_id, first_page["cursor"])
        except ToolRejection as exc:
            access.append(dict(actor=actor, id=report_id, readable=False, reason=str(exc)))
        else:
            access.append(
                dict(
                    actor=actor,
                    id=report_id,
                    readable=True,
                    exact_error_in_returned_page=key_error in page["page"]["text"],
                )
            )
    try:
        world._action_read_work_event(B, PROJECT, native["report_event"]["sequence"])
        member_event = "readable"
    except (ValueError, ToolRejection) as exc:
        member_event = str(exc)
    diag = native["diagnostic_summary"]
    return dict(
        worker_requests=worker_stats,
        strategy_requests=osa_stats,
        broad_step=62,
        evidence_in_full_report=dict(
            report_id=rid,
            body_characters=len(report["body"]),
            pages=len(report["pages"]),
            first_keyerror_page_zero_based=first_page["index"],
            body_hash=report["body_sha256"],
        ),
        worker_default_summary=dict(
            failed_nodes_listed=len(diag["failed_tests"]),
            failures_omitted=diag["omitted_failure_records"],
            excerpt_characters=sum(len(v["text"]) for v in diag["excerpts"]),
            explicit_keyerror_in_excerpt=any(key_error in v["text"] for v in diag["excerpts"]),
            offered_page_indices=[v["page_index"] for v in diag["detail_pages"]],
            keyerror_on_offered_pages=[
                key_error in report["pages"][v["page_index"]]["text"] for v in diag["detail_pages"]
            ],
        ),
        project_graph_examples=groups,
        case_group_count_if_one_example_per_distinct_error=len(
            set(
                read(AUDIT / "public-controls.json")["tests"]["locked_observed"][
                    "failure_signatures"
                ]
            )
        ),
        native_report_access_control=access,
        peer_work_event_access=member_event,
        actual_report_read_attempts=[
            dict(
                step=i,
                actor=o["worker_id"],
                args=o["decision"]["arguments"],
                ok=o["response"]["ok"],
            )
            for i, o in enumerate(outcomes, 1)
            if (o.get("decision") or {}).get("action") == "read_test_result"
        ],
        source_evidence_before_bug=sorted(
            n
            for n, r in workers.items()
            if n <= 45 and r["who"] == A and message_contains(r["wire"], "axis_key = sub[axis]")
        ),
        source_evidence_after_red={
            who: sorted(
                n
                for n, r in later.items()
                if r["who"] == who and message_contains(r["wire"], 'sub["xy"]')
            )
            for who in (A, B)
        },
    )


def evidence_order(world, outcomes, strategies):
    broad, narrow = [outcomes[n - 1]["response"]["result"] for n in (62, 64)]
    red, green = [v["report_event"]["sequence"] for v in (broad, narrow)]
    audit = world.audit_state()
    tests = audit["tests"]
    events = world.state["software_events"]
    nodes = {n: root_pytest_nodes(events[n - 1]) for n in (red, green)}
    assert (
        tests[str(red)]["tree_hash"]
        == tests[str(green)]["tree_hash"]
        == CASE["endpoints"]["code"]["tree"]
    )
    only = set(nodes[green]) - set(nodes[red])
    disputed = set(n for n, v in nodes[red].items() if v == "failed").intersection(nodes[green])
    controls = []
    # Change the receipt order in memory only; keep code, work ownership and outstanding case identities fixed.
    try:
        for order in ([red], [red, green], [green, red]):
            audit["tests"] = {str(seq): tests[str(seq)] for seq in order}
            v = world.final_validation(A)
            controls.append(
                dict(
                    order=order,
                    stage=v["stage"],
                    exact_final_test=v["exact_final_test"],
                    unresolved=v["still_failing_public_cases"]["count"],
                    semantic=v["semantic_status"],
                )
            )
    finally:
        audit["tests"] = tests
    checks = {}
    identity = world.org_current_identity(A)
    # Native freshness guard, evaluated on the two actual event prefixes.
    try:
        for cut in (red, green):
            world.state["software_events"] = events[:cut]
            try:
                passed = world._fresh_test(A, identity, ["work_root"], must_pass=True)
            except ToolRejection as exc:
                checks[cut] = dict(accepted=False, reason=str(exc))
            else:
                checks[cut] = dict(accepted=True, test_sequence=passed["sequence"])
    finally:
        world.state["software_events"] = events
    gate = Events()
    gate_replay = {}
    for step, seq in ((62, red), (64, green)):
        gate_replay[step] = gate.observe(
            step, outcomes[step - 1], {"executed_public_nodes": nodes[seq]}
        )
    # Reconstruct the original repository's same-command journal and check its hash
    # against the independent public run before supplying a prior to the observer.
    observed = read(AUDIT / "public-controls.json")
    new_failures = set(observed["newly_failed_nodes"])
    prior_nodes = {
        node: "passed" if node in new_failures else result for node, result in nodes[red].items()
    }
    assert (
        sha256(json.dumps(prior_nodes, sort_keys=True).encode()).hexdigest()
        == (observed["tests"]["original_repository"]["named_outcomes_sha256"])
    )
    initial_ref = {**broad["source_reference"], "version_id": "v1"}
    original = world._bundle(A, reference=initial_ref)[2]
    assert (
        tree_manifest(original["files"], original["entry_metadata"])["tree_sha256"]
        == (observed["tests"]["original_repository"]["tree"])
    )
    baseline_outcome = dict(
        worker_id=A,
        decision={"action": "run_tests", "arguments": {"selection": tests[str(red)]["selection"]}},
        response={
            "ok": True,
            "command_id": "offline-baseline-comparison",
            "result": {"executed": True, "source_reference": initial_ref},
        },
    )
    with_prior = Events()
    with_prior.observe(1, baseline_outcome, {"executed_public_nodes": prior_nodes})
    differential_trigger = with_prior.observe(
        62, outcomes[61], {"executed_public_nodes": nodes[red]}
    )
    states = {}
    for n, frames in sorted(strategies.items()):
        pg = json.loads(frames["draft"]["wire"]["messages"][-1]["content"])["project"]
        v = pg["candidate_validation"]
        states[n] = dict(
            trigger=pg["trigger"]["type"],
            trigger_reason=pg["trigger"].get("reason"),
            stage=v["stage"],
            semantic=v["semantic_status"],
            latest=v["exact_final_test"],
            remaining_failed=(v.get("still_failing_public_cases") or {}).get("count", 0),
            representative_errors=[
                e["exception"]
                for t in pg.get("test_relevance", [])
                if t["sequence"] == red
                for e in t["representative_failures"]
            ],
        )
    return dict(
        broad_seq=red,
        narrow_seq=green,
        narrow_passes=len(nodes[green]),
        narrow_names_absent_from_broad=sorted(only),
        narrow_reran_failed_nodes=sorted(disputed),
        identical_passed_in_broad=sum(
            nodes[red].get(k) == v == "passed" for k, v in nodes[green].items()
        ),
        native_order_control=controls,
        freshness_guard_on_actual_prefixes=checks,
        first_broad_failure_and_same_tree_subset_triggers=gate_replay,
        same_observer_with_offline_baseline=dict(
            type=differential_trigger["type"],
            target=differential_trigger["target"],
            from_the_63_new_failures=differential_trigger["target"] in new_failures,
        ),
        strategy_states=states,
        fixed_at_66=outcomes[65]["response"]["result"].get("patch_id"),
        work_completion_at_75_test=outcomes[74]["response"]["result"]["test_sequence"],
        attempted_submission_at_77=outcomes[76]["response"]["result"],
    )


def assignment_flow(outcomes, workers, strategies, charges):
    natural = [outcomes[i - 1]["decision"]["arguments"]["body"] for i in (22, 23)]
    explicit = outcomes[57]["decision"]["arguments"]["organization_request"]["file_scope"]
    paths = sorted(explicit["paths"])
    files = read(EP / "actor/initial-tree.json")["files"]
    norm = " and ".join(paths) + "."
    work = {}
    for i in (22, 23, 58):
        reply = outcomes[i - 1]["response"]["result"]
        work[i] = dict(
            public_project_message=reply.get("message_sequence"),
            request_for_osa=(reply.get("strategy_request") or {}).get("id"),
        )
    linked = []
    for n in (68, 70):
        frames = strategies[n]
        req = outcomes[n - 1]["response"]["result"]
        c = req["channel_request"]
        state = read(EP / "decisions" / f"{n:04}" / "state.json")
        reply = frames["draft"]["reply"]
        linked.append(
            dict(
                step=n,
                id=c["id"],
                request_basis=c["request_basis"],
                content=c["content_id"],
                patch_id=c["patch_id"],
                delivered=req["delivered"],
                recipient_tree=state["execution_access"][B]["workspace_tree"],
                missing_execution_fields=sorted({"cost", "product"} - reply.keys()),
                strategy_tokens=charges[n]["osa"],
            )
        )
    latest = outcomes[76]["response"]["result"]["package_chain"]
    return dict(
        files_named_on_both_sides=[k for k in paths if all(k in s for s in natural)],
        parsed_worker_commitment=sorted(scope.committed_files(natural[0], files)),
        parsed_owner_offer=scope.offered_files(natural[1], paths, files),
        same_files_recognized_in_control=dict(
            worker=sorted(scope.committed_files("I will edit " + norm, files)),
            owner=scope.offered_files("You own " + norm, paths, files),
        ),
        structured_request_offered_at_24="file_scope"
        in workers[24]["tools"]["send_message"]["properties"]["organization_request"]["properties"],
        real_requests=work,
        between_agreement_and_formal_request=dict(
            interval=[24, 57],
            total_tokens=sum(c.total() for n, c in charges.items() if 24 <= n <= 57),
            peer_tokens=sum(
                charges[n]["agent"] for n, r in workers.items() if 24 <= n <= 57 and r["who"] == B
            ),
            peer_requests=sum(24 <= n <= 57 and r["who"] == B for n, r in workers.items()),
        ),
        already_integrated_at_67={
            k: outcomes[66]["response"]["result"][k]
            for k in (
                "patch_id",
                "paths",
                "source_reference",
                "files_sha256",
                "entry_metadata_sha256",
                "conflict_count",
            )
        },
        repeated_handoffs=linked,
        stalled_decision_step=73,
        peer_steps_since_integration_through_stall=sorted(
            n for n, r in workers.items() if 67 < n <= 73 and r["who"] == B
        ),
        submit_status=outcomes[76]["response"]["result"]["submitted"],
        obligations_at_submit=[
            {
                k: v[k]
                for k in ("task_id", "scope", "owner", "missing", "independent_review_required")
            }
            for v in latest["packages"]
        ],
        reopen_in_paid_owner_requests_after_completion=sorted(
            n
            for n, r in workers.items()
            if n > 75 and r["who"] == A and "reopen_work" in r["tools"]
        ),
    )


def substantive_review_control(text_only_reply):
    """Separate a real outstanding critique from an approving comment, with no activation."""
    previous = next(r for r in read(prior.ART / "results.json")["rows"] if r["task"] == SEA)
    ep = ROOT / previous["episode"]
    state = read(ep / "decisions/0026/state.json")
    suffix = state["decision_key"] + ":critic"
    (source,) = [
        f
        for f in (ep / "osa-api").glob("*/request.json")
        if read(f)["payload"]["request_id"].endswith(suffix)
    ]
    actual = read(source)["payload"]["wire"]
    candidate = json.loads(actual["messages"][-1]["content"])["decision"]
    critique = read(source.with_name("response.json"))
    policy.compile_choice(state, candidate)

    def tool_reply(fields):
        fn = {"name": "activate_organization", "arguments": json.dumps(fields)}
        return {"choices": [{"message": {"tool_calls": [{"type": "function", "function": fn}]}}]}

    outcomes = {}
    for label, last in (
        ("recorded_text_without_tool_call", text_only_reply),
        ("explicit_structured_abstention", tool_reply({"choice": "ABSTAIN"})),
    ):
        inputs = {"draft": tool_reply(candidate), "critic": critique, "targeted_repair": last}
        answer, steps = policy.assess(state, lambda wire, phase: inputs[phase])
        if [part["phase"] for part in steps] != list(inputs):
            raise ValueError("The substantive critique did not enter the intended repair stage")
        outcomes[label] = dict(
            choice=answer["choice"],
            original_choice_retained=answer["choice"] == candidate["choice"],
            repair_error=steps[-1].get("error"),
        )
    return dict(
        method="CPU-only combination of the complete v268 step-26 proposal and its own substantive critic reply "
        "with two repair completions. Neither case dispatches a worker or changes an organization.",
        historic_request=receipt(source),
        historic_critique=receipt(source.with_name("response.json")),
        historic_disposition=read(ep / "decisions/0026/decision.json")["status"],
        outcomes=outcomes,
    )


def decision_replay(strategies, world):
    step = 58
    folder = EP / "decisions" / f"{step:04}"
    s, t = read(folder / "state.json"), read(folder / "assessment.json")
    actual = strategies[step]
    replies = []

    def ask(wire, phase):
        frame = actual[phase]
        if frame["wire"] != wire:
            raise ValueError("Offline decision request differs from the archived wire")
        replies.append(phase)
        return read(ROOT / frame["response_file"])

    final, trace = policy.assess(s, ask)
    recorded = world.audit_state()["patch_journal"][s["decision_key"]]["decision"]
    if trace != t or final != recorded:
        raise ValueError("Archived controller behavior did not replay")
    repair = actual["targeted_repair"]
    raw = read(ROOT / repair["response_file"])
    spec = repair["wire"]["tools"][0]["function"]["parameters"]
    return dict(
        step=step,
        phases=replies,
        eligible_choice=final["choice"] in s["candidates"],
        critic_entries=actual["critic"]["reply"]["findings"],
        finish_reason=raw["choices"][0]["finish_reason"],
        returned_tool_calls=len(raw["choices"][0]["message"].get("tool_calls") or []),
        repair_parse_error=t[-1].get("error"),
        repair_usage=raw["usage"]["total_tokens"],
        repair_body_is_json_object=isinstance(
            json.loads(raw["choices"][0]["message"]["content"]), dict
        ),
        empty_patch_valid_for_repair_schema=Draft202012Validator(spec).is_valid({}),
        applied_equals_original_bound_draft=final
        == policy.bind_decision(s, actual["draft"]["reply"]),
        applied_status=read(folder / "decision.json")["status"],
        replay_equals_archived_trace=True,
        provider_responses={k: receipt(ROOT / r["response_file"]) for k, r in actual.items()},
        substantive_critique_cpu_control=substantive_review_control(raw),
    )


def graded_causes():
    source = ROOT / CASE["official_code"]["path"]
    log = source.with_name("test_output.txt")
    sections = {}
    for title, block in re.findall(
        r"^_{3,} ([^\n]+?) _{3,}\n([\s\S]*?)(?=^_{3,} |^={3,} |\Z)", log.read_text(), re.M
    ):
        first = next(
            (l[1:].strip() for l in block.splitlines() if l.startswith("E ") and l[1:].strip()),
            None,
        )
        if first:
            sections.setdefault(title, []).append(first)
    counts = {}
    for group in ("FAIL_TO_PASS", "PASS_TO_PASS"):
        values = Counter()
        for node in CASE["official_code"]["tests"][group]["failed"]:
            (reason,) = sections[node.partition("::")[2].replace("::", ".")]
            values[reason] += 1
        counts[group] = dict(values)
    regressions = set(CASE["official_code"]["tests"]["PASS_TO_PASS"]["failed"])
    measured = set(read(AUDIT / "public-controls.json")["newly_failed_nodes"])
    return dict(
        groups=counts,
        public_official_regression_node_overlap=len(regressions & measured),
        identical_regression_node_sets=regressions == measured,
        log=receipt(log),
        report=receipt(source),
    )


def trace_audit():
    outcomes = read(EP / "boundary.json")["outcomes"]
    _, workers, strategies, charges, physical = transactions(EP, outcomes)
    total = sum(v.total() for v in charges.values())
    if (total, physical.total()) != (
        CASE["usage"]["usage"]["total_tokens"],
        CASE["usage"]["usage"]["calls"],
    ):
        raise ValueError("Audited calls do not reconcile to the paid usage")
    for step, frames in strategies.items():
        for entry in read(EP / "decisions" / f"{step:04}" / "phase-usage.json"):
            wire = frames[entry["phase"]]["wire"]
            assert (
                entry["wire_sha256"]
                == sha256(json.dumps(wire, sort_keys=True).encode()).hexdigest()
            )
    world = readonly_world()
    return dict(
        task=SEA,
        model_calls_added=0,
        boundary=receipt(EP / "boundary.json"),
        locked_patch=receipt(EP.parent / "locked.patch"),
        sources=receipt(PROTOCOL),
        provider_calls=dict(physical),
        total_tokens=total,
        available_after_broad_test=5_000_000
        - sum(v.total() for n, v in charges.items() if n <= 62),
        charged_after_broad_test=sum(v.total() for n, v in charges.items() if n > 62),
        official_scoped_errors=graded_causes(),
        visibility=visibility(outcomes, workers, strategies, world),
        green_subset=evidence_order(world, outcomes, strategies),
        assignments=assignment_flow(outcomes, workers, strategies, charges),
        original_decision_control=decision_replay(strategies, world),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["public-controls"]:
        base.save(AUDIT / "public-controls.json", public_controls())
    elif sys.argv[1:] == ["trace"]:
        base.save(AUDIT / "trajectory.json", trace_audit())
    else:
        raise ValueError("Expected public-controls or trace")
