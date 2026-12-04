"""Post-run audit of code-correct v271 tasks. Controls never write to the original episodes."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_osa_gap3_v267 as base
from audit_gap3_trajectories_v267 import A, B, receipt, transactions
from probe_osa_gap2_v268 import apply_text_patch
from run_managed_coding import Actor, runtime
from proworksim import software_assignment_contract as contract
from proworksim.repository_sources_v054 import tree_manifest
from proworksim.software_context_builder_v230 import object_text
from proworksim.software_evidence_v262 import configure_risks
from proworksim.software_graph_controller_v228 import PROJECT
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.storage import Store
from proworksim.tool_outcomes import ToolRejection

ROOT = base.ROOT
ART = ROOT / "artifacts/osa-remaining9-v271"
AUDIT = ART / "closeout-audit"
PYLINT = "pylint-dev__pylint-4970"
SKLEARN = "scikit-learn__scikit-learn-14629"
SYMPY = "sympy__sympy-13878"
XARRAY = "pydata__xarray-3993"
READ = base.read


def rows_and_specs():
    rows = READ(ART / "results.json")["rows"]
    specs = {r["instance_id"]: r for r in READ(ART / "protocol.json")["rows"]}
    return {r["task"]: r for r in rows}, specs


class FrozenStore(Store):
    def save(self, state):
        raise RuntimeError("Writing archived state is outside this audit")

    def put(self, *args, **kwargs):
        raise RuntimeError("Writing archived artifact versions is outside this audit")


def frozen_world(ep, spec):
    world = object.__new__(contract.World)
    world.store = FrozenStore(ep / "prepared/world")
    world.state = world.store.load()
    world.bundle_cache = BundleCache()
    configure_risks(world, spec)
    return world


def groups(reply):
    text = reply["groups"]["public_repository_tests"]["output"]
    if sha256(text.encode()).hexdigest() != reply["execution"]["stdout_sha256"]:
        raise ValueError("Incomplete public output")
    return text


def sympy_errors(stdout):
    pattern = r"^_{4,}\s+(sympy/[^\s]+\.py:test_[^\s]+)\s+_{4,}[ \t]*$"
    parts = re.split(pattern, stdout, flags=re.M)[1:]
    result = {}
    for node, detail in zip(parts[::2], parts[1::2], strict=True):
        errors = re.findall(r"^([\w.]+(?:Error|Exception|Warning): .+)$", detail, re.M)
        if len(errors) != 1 or node in result:
            raise ValueError(f"Ambiguous public SymPy traceback for {node}")
        result[node] = errors[0]
    return result


def change_fixture(source):
    start = source.index("    linter = PyLinter(", source.index("def _duplicate_code_messages("))
    end = source.index("\n\ndef test_zero_min_similarity_lines", start)
    replacement = """    from pylint.lint import Run

    reporter = Reporter()
    Run(
        ["--rcfile=/dev/null", "--disable=all", "--enable=R0801",
         "--persistent=no", "--score=no", "--reports=no",
         f"--min-similarity-lines={min_similarity_lines}", *_SIMILAR_LINES_INPUTS],
        reporter=reporter, exit=False,
    )
    return [code for code in reporter.message_ids if code == "R0801"]
"""
    return source[:start] + replacement + source[end:]


def public_variants(task, original, locked):
    if task == PYLINT:
        path = "tests/checkers/unittest_similar.py"
        test = change_fixture(locked[path])
        return [
            ("locked_code_corrected_test_setup", {**locked, path: test}),
            ("original_code_same_test_setup", {**original, path: test}),
        ]
    path = "sympy/utilities/runtests.py"
    rule = "warnings.filterwarnings('error', '.*', DeprecationWarning, module='sympy.*')"
    # This public runner has a separate doctest path; only the unit-test path is exercised.
    match = next(line for line in locked[path].splitlines() if line.strip() == rule)
    indent = match[: len(match) - len(match.lstrip())]
    exception = indent + (
        'warnings.filterwarnings("ignore", '
        """r"Using or importing the ABCs from 'collections' instead of from 'collections[.]abc'", """
        'DeprecationWarning, module="sympy.*")'
    )
    changed = locked[path].replace(match, match + "\n" + exception, 1)
    return [
        ("locked_final_unmodified", locked),
        ("same_final_with_one_legacy_warning_excluded", {**locked, path: changed}),
    ]


def public_control(task, row, spec, folder):
    ep = ROOT / row["episode"]
    selection_index = 6 if task == PYLINT else 3
    request = READ(ep / "public-test-rpc" / f"test-{selection_index:04d}" / "request.json")
    actor = Actor(spec, folder / "actor")
    results = []
    try:
        actor.start()
        deadline = runtime.first.M.DispatchDeadline(soft_seconds=220, hard_seconds=260)
        actor.bind_deadline(deadline)
        actor.world = SimpleNamespace(scheduled_member=A, live_members=lambda: (A,))
        original = actor.baseline
        patch = (ep.parent / "locked.patch").read_bytes()
        assert sha256(patch).hexdigest() == row["endpoints"]["code"]["patch"]
        locked, metadata = apply_text_patch(original, patch.decode())
        assert tree_manifest(locked, metadata)["tree_sha256"] == row["endpoints"]["code"]["tree"]
        for index, (label, files) in enumerate(public_variants(task, original["files"], locked), 1):
            tree = tree_manifest(files, metadata)["tree_sha256"]
            run = actor.test(
                files=files,
                entry_metadata=metadata,
                request={
                    **request,
                    "actor_id": A,
                    "call_index": index,
                    "tree_sha256": tree,
                    "source_reference": {
                        "object_id": "post-run-public-control",
                        "version_id": label,
                    },
                    "hard_deadline_monotonic": deadline.hard_at,
                },
            )
            ex = run["execution"]
            assert ex["command_executed"] and not ex["timed_out"] and not ex["hidden_evaluator"]
            assert (
                ex["input_tree_sha256"] == tree
                and ex["public_test_selection"] == request["public_test_selection"]
            )
            stdout = groups(run)
            cases = {}
            if task == PYLINT:
                (session,) = [s for s in ex["test_evidence"]["sessions"] if s["root"]]
                cases = {
                    r["nodeid"]: r["outcome"]
                    for r in session["test_reports"]
                    if r["phase"] == "call" and "min_similarity_lines_" in r["nodeid"]
                }
                assert len(cases) == 2
            else:
                cases = sympy_errors(stdout)
                assert len(cases) == ex["counts"]["errors"]
            results.append(
                dict(
                    variant=label,
                    tree_sha256=tree,
                    counts=ex["counts"],
                    cases=cases,
                    stdout_sha256=ex["stdout_sha256"],
                    argv=ex["argv"],
                    failure_lines=[
                        line[:220] for line in stdout.splitlines() if line.startswith("E ")
                    ][:4],
                )
            )
    finally:
        actor.close()
    return dict(
        task=task,
        image=spec["image_name"],
        frozen_candidate=row["endpoints"]["code"]["tree"],
        official_score_unchanged=True,
        actor_removed=READ(folder / "actor/cleanup.json")["owned_actor_removed"],
        runs=results,
    )


def public():
    rows, specs = rows_and_specs()
    controls = []
    scratch = base.RUN / "generation/osa-remaining9-v271/scratch"
    for task in (PYLINT, SYMPY):
        with TemporaryDirectory(dir=scratch, prefix="postrun-public-") as temp:
            controls.append(public_control(task, rows[task], specs[task], Path(temp)))
    base.save(
        AUDIT / "public-controls.json",
        dict(controls=controls, new_model_calls=0, official_reruns=0),
    )


def compact_gaps(gaps):
    return [
        {k: g[k] for k in ("kind", "task_id", "owner", "missing", "count") if k in g} for g in gaps
    ]


def probe_action(world, actor, tool, args, index):
    """Evaluate work-state eligibility only, using a process-private state and real native handlers."""
    world.scheduled_member = actor
    world.require_scheduled_actions = True
    world._operation_context = {"operation_id": f"post-run-control-{index}"}
    try:
        value = world._tool_project_action(actor, PROJECT, tool, args)
    except ToolRejection as exc:
        return dict(tool=tool, actor=actor, rejected=exc.rejection["code"], message=str(exc))
    return dict(
        tool=tool,
        actor=actor,
        **{
            k: value[k]
            for k in (
                "submitted",
                "delivery_id",
                "handoff_sequence",
                "patch_id",
                "review_id",
                "decision",
                "reviewed_tasks",
                "artifact_already_integrated",
            )
            if k in value
        },
        missing_by_package={
            p["task_id"]: p["missing"] for p in value.get("package_chain", {}).get("packages", [])
        },
    )


def terminal_state(ep, row, spec):
    w = frozen_world(ep, spec)
    ready = w._action_delivery_readiness(A, PROJECT)
    val = ready["final_validation"]
    assert val["tree_hash"] == row["endpoints"]["code"]["tree"]
    result = dict(
        ready_to_submit=ready["ready_to_submit"],
        state=ready["state"],
        stage=val["stage"],
        final_source=val["source_reference"],
        final_tree=val["tree_hash"],
        exact_test=val["exact_final_test"],
        fixed_patch=val["patch_id"],
        gaps=compact_gaps(ready["gaps"]),
        next_actions=[
            dict(actor=a.get("actor"), tools=a.get("tools") or [a.get("tool")])
            for a in ready["next_actions"]
        ],
    )
    if row["endpoints"]["delivery"]["resolved"]:
        return result
    result["hypothetical_submit_on_recorded_state"] = probe_action(
        w, A, "submit_integration", {}, 1
    )
    if row["task"] == PYLINT:
        pinned = w._bundle(A, patch_id="patch-1")[2]
        final = w._bundle(A, reference=val["source_reference"])[2]
        changed = sorted(
            p
            for p in set(pinned["files"]) | set(final["files"])
            if any(pinned[k].get(p) != final[k].get(p) for k in ("files", "entry_metadata"))
        )
        assert changed == ["tests/checkers/unittest_similar.py"]
        result["changed_between_first_fixed_v4_and_final_v10"] = changed
    if row["task"] != SKLEARN:
        return result
    patch = w._patch("patch-2")
    proof = dict(
        task_review_risks=w.review_risks,
        package_authors={k: sorted(v["authors"]) for k, v in w.dynamic()["work"].items()},
        package_review_required={k: w._review_needed(k) for k in w.dynamic()["work"]},
        recipient_holds_patch=patch["patch_id"] in w._bundle(B)[2]["included_patch_ids"],
        formal_handoff_in_trace=w._handoff_to(patch, B),
        patch2_review_scopes_before=w._review_scopes(B, patch),
        recorded_reviews=[
            {k: r[k] for k in ("patch_id", "actor_id", "decision")}
            for r in w.org_state()["reviews"]
        ],
        signer_editable_packages=w._editable_packages(A),
    )
    try:
        w._review_permission(B, patch["patch_id"])
    except ToolRejection as exc:
        proof["review_gate_before"] = exc.rejection["code"]
    else:
        proof["review_gate_before"] = "allowed"
    proof["hypothetical_handoff"] = probe_action(
        w,
        A,
        "handoff_patch",
        dict(patch_id=patch["patch_id"], to_member=B, message="Review this published version."),
        2,
    )
    proof["patch2_review_scopes_after_handoff"] = w._review_scopes(B, patch)
    proof["hypothetical_accept_existing_test"] = probe_action(
        w,
        B,
        "org_review_patch",
        dict(
            patch_id=patch["patch_id"],
            decision="accept",
            reason="Post-run control using the prior same-content test after integration.",
        ),
        3,
    )
    proof["package_gaps_after_control"] = compact_gaps(
        w._action_delivery_readiness(A, PROJECT)["gaps"]
    )
    proof["hypothetical_submit_after_review"] = probe_action(w, A, "submit_integration", {}, 4)
    proof["tree_after_control"] = w._tree_hash(A, w.org_current_identity(A))
    assert proof["tree_after_control"] == val["tree_hash"]
    result["scikit_review_control"] = proof
    return result


def public_receipts(ep, outcomes, task):
    executed = []
    for n, o in enumerate(outcomes, 1):
        action = (o.get("decision") or {}).get("action")
        v = (o.get("response") or {}).get("result") or {}
        if action in {"run_tests", "run_patch_review_tests"} and v.get("executed"):
            executed.append((n, o["worker_id"], action, v))
    data = []
    for (n, actor, action, v), f in zip(
        executed, sorted((ep / "public-test-rpc").glob("*/response.json")), strict=True
    ):
        raw = READ(f)
        ex = raw["execution"]
        journal = v["versioned_test"]
        assert (ex["input_tree_sha256"], ex["source_reference"], ex["actor_id"]) == (
            journal["tree_hash"],
            v["source_reference"],
            actor,
        )
        stdout = groups(raw)
        result = dict(
            step=n,
            actor=actor,
            action=action,
            source=v["source_reference"],
            tree=journal["tree_hash"],
            sequence=journal["test_sequence"],
            passed=v["passed"],
            counts=ex["counts"],
            selection=ex["public_test_selection"],
            comparison=(raw.get("baseline_comparison") or {}).get("status"),
            open_summary=(journal.get("public_failure_summary") or {}).get("counts"),
            stdout_sha256=ex["stdout_sha256"],
        )
        if task == PYLINT and not v["passed"]:
            result["failed_cases"] = [
                s.split(" - ", 1)[0] for s in re.findall(r"^FAILED (.+)$", stdout, re.M)
            ]
            result["exceptions"] = dict(
                Counter(s.strip() for s in re.findall(r"^E\s+(.+)$", stdout, re.M) if "Error:" in s)
            )
        if task == SYMPY:
            result["named_exceptions_from_stdout"] = sympy_errors(stdout)
            assert len(result["named_exceptions_from_stdout"]) == ex["counts"]["errors"]
            result["native_named_reports"] = sum(
                len(s.get("test_reports", [])) for s in ex["test_evidence"]["sessions"] if s["root"]
            )
        data.append(result)
    return data


def case_audit(row, spec):
    ep = ROOT / row["episode"]
    b = READ(ep / "boundary.json")
    outcomes = b["outcomes"]
    _, workers, _, charges, calls = transactions(ep, outcomes)
    metas = {
        m["request_id"]: m
        for f in (ep / "telemetry/worker").glob("*/manifest.json")
        if (m := READ(f)).get("request_id")
    }
    remaining = 5_000_000
    steps = []
    for n, o in enumerate(outcomes, 1):
        before = remaining
        remaining -= sum(charges[n].values())
        d = o.get("decision") or {}
        response = o.get("response") or {}
        args = d.get("arguments") or {}
        step = dict(
            step=n,
            actor=o["worker_id"],
            action=d.get("action") or o["status"],
            before=before,
            after=remaining,
            charges=dict(charges[n]),
        )
        if args.get("path"):
            step["path"] = args["path"]
        rej = (response.get("error") or {}).get("rejection") or {}
        if rej:
            step["rejection"] = rej.get("code")
        if n in workers:
            call = workers[n]
            m = metas[call["id"]]
            if m.get("snapshots"):
                shown = object_text(
                    call["wire"]["messages"][m["snapshots"][-1]["index"]]["content"]
                )
                raw = shown.get("observation") or {}
                ready = raw.get("delivery_readiness") or {}
                hint = shown.get("delivery_gap") or {}
                step["wire"] = call["wire_sha256"]
                if isinstance(ready, dict) and type(ready.get("ready_to_submit")) is bool:
                    step.update(
                        ready=ready.get("ready_to_submit"),
                        gaps=compact_gaps(ready.get("gaps", [])),
                        next_actions=[
                            dict(actor=a.get("actor"), tools=a.get("tools") or [a.get("tool")])
                            for a in ready.get("next_actions", [])
                        ],
                        final_stage=(ready.get("final_validation") or {}).get("stage"),
                    )
                if hint:
                    step["closeout_hint"] = {
                        k: hint[k]
                        for k in ("next_tool", "available_team_tokens", "source_reference")
                        if k in hint
                    }
                step["review_tools"] = sorted(
                    set(call["tools"])
                    & {"open_patch_review", "run_patch_review_tests", "org_review_patch"}
                )
                step["actual_submit_tool_offered"] = "submit_integration" in call["tools"]
        steps.append(step)
    model = b["team_budget"]["model"]
    assert (
        remaining == model["available_tokens"] == 5_000_000 - row["usage"]["usage"]["total_tokens"]
    )
    assert sum(calls.values()) == row["usage"]["usage"]["calls"]
    denied = {
        c["member"]: {
            k: c["rejected_reservation"][k]
            for k in ("input_token_reservation", "output_token_reservation", "token_reservation")
        }
        for c in model["records"].values()
        if c["status"] == "admission_rejected"
    }
    tests = public_receipts(ep, outcomes, row["task"])
    true_ready = [s["step"] for s in steps if s["actor"] == A and s.get("ready") is True]
    official_output = ROOT / Path(row["official_code"]["path"]).with_name("test_output.txt")
    official_lines = official_output.read_text(errors="replace").splitlines()
    # The charge summaries cover every archived call. Detailed source and permission records
    # are retained from the start of the relevant verification sequence in each case.
    start = {PYLINT: 37, SKLEARN: 57, SYMPY: 52, XARRAY: 59}[row["task"]]
    info = dict(
        task=row["task"],
        official_report=row["official_code"],
        official_code=row["endpoints"]["code"]["resolved"],
        official_log=receipt(official_output),
        grader_test_preparation=[
            line for line in official_lines if line.startswith("+ git checkout ")
        ][:1],
        historical_delivery=row["endpoints"]["delivery"],
        outcomes_receipt=receipt(ep / "boundary.json"),
        final_world_state=receipt(ep / "prepared/world/control/state.json"),
        provider_calls=dict(calls),
        signer_requests=sum(w["who"] == A for w in workers.values()),
        signer_explicit_readiness_in_request=sum(s["actor"] == A and "ready" in s for s in steps),
        signer_saw_ready_steps=true_ready,
        actual_submissions=[s["step"] for s in steps if s["action"] == "submit_integration"],
        remaining_team_tokens=remaining,
        next_refused_reservations=denied,
        ending=terminal_state(ep, row, spec),
        tests=tests,
        actual_tokens_before_detailed_timeline=5_000_000 - steps[start - 1]["before"],
        timeline=steps[start - 1 :],
    )
    if row["task"] == SYMPY:
        first, second, third, fourth = [t["named_exceptions_from_stdout"] for t in tests]
        info["exception_comparison"] = dict(
            original_only=sorted(first.keys() - second),
            candidate_only=sorted(second.keys() - first),
            same_exception=sum(first[k] == second[k] for k in first.keys() & second.keys()),
            narrow_same_cases_and_errors=third == fourth,
        )
        finish = b["finish_reviews"][B]
        finish_step = next(
            s["step"] for s in steps if s["actor"] == B and s["action"] == "staff_done"
        )
        later = [
            s
            for s in steps
            if s["step"] > finish_step and s["actor"] == B and "agent" in s["charges"]
        ]
        info["partner_finish_review"] = dict(
            step=finish_step,
            native_state=outcomes[finish_step - 1]["response"]["worker_state"],
            intent_accepted=[e["accepted_finish"] for e in finish["events"]],
            subsequent_paid_member_steps=[s["step"] for s in later],
            subsequent_member_tokens=sum(s["charges"]["agent"] for s in later),
        )
    return info


def trajectory():
    rows, specs = rows_and_specs()
    focus = [r for r in rows.values() if r["endpoints"]["code"]["resolved"]]
    assert {r["task"] for r in focus} == {PYLINT, SKLEARN, SYMPY, XARRAY}
    src = READ(ART / "protocol.json")["code"]
    assert all(base.digest(ROOT / p) == h for p, h in src.items())
    results = [case_audit(r, specs[r["task"]]) for r in focus]
    base.save(
        AUDIT / "trajectory.json",
        dict(
            panel=receipt(ART / "results.json"),
            frozen_code=receipt(ART / "protocol.json"),
            panel_tasks=len(rows),
            formal_submissions=sum(
                bool(r["endpoints"]["delivery"].get("tree")) for r in rows.values()
            ),
            extra_model_calls=0,
            official_scores_changed=0,
            public_controls=receipt(AUDIT / "public-controls.json"),
            cases=results,
        ),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["public"]:
        public()
    elif sys.argv[1:] == ["trajectory"]:
        trajectory()
    else:
        raise SystemExit("Expected public or trajectory")
