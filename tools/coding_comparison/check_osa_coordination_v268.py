"""Exercise the current SDK with a local scripted provider and replay three immutable v267 traces."""

from copy import deepcopy
import importlib.util
import json
import shutil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "tools")]
import check_membership_v247 as fixture
import run_managed_coding as managed
from proworksim import (
    software_assignment_contract as contract,
    software_assignment_policy as policy,
)
from proworksim import software_work_scope as scope, software_work_test_evidence as checks
from proworksim.software_fixed_organization_clone_v131 import clone_function
from proworksim.software_organization_performance_v214 import BundleCache
from proworksim.software_osa_events_v264 import Events
from proworksim.storage import Store

A, B, _ = fixture.POOL


def decision(next_action, key="KEEP", source="work_root", first="begin_work", kind="code"):
    d = dict(
        choice=key,
        assessment=dict(event="public worker request", evidence=["trigger"], confidence="high"),
        comparison="Use the named worker on the authorized files.",
        current_path=dict(
            actor=A,
            next_action=next_action,
            obligation="public behavior",
            blocker="partner has no editable package",
        ),
        reevaluate=dict(trigger="A versioned result is available", evidence="public test receipt"),
    )
    if key != "KEEP":
        d.update(
            product=dict(
                kind=kind,
                new_finding="an independently authored tested change",
                receiver=A,
                first_tool=first,
                use_if="the patch matches the public behavior",
                source=source,
                verification_input="value",
                expected="2",
                independent_basis="public issue assertion",
                exit_when="the named patch is received",
            ),
            cost=dict(
                input_tokens=1000, output_tokens=200, reason="one working turn and verification"
            ),
        )
    return d


def sdk(root, started=False):
    queue, wires = {}, {}

    def scripted(m, wire):
        wires[m] = wire
        return queue.pop(m, ("list_files", {}))

    def scene(w, rt, folder):
        w.freeze_worker_graph()
        observer = managed.Observer(None, "coverage", "O2")
        task = dict(
            stratum="normal",
            requirements=[
                dict(id="behavior", exact_public_quote="assert value == 2"),
                dict(id="regression", exact_public_quote="preserve existing APIs"),
            ],
        )
        public = dict(
            instance_id="sdk-control",
            base_commit="fixture",
            problem_statement="assert value == 2\npreserve existing APIs",
        )
        observer.attach(w, rt, task, folder, managed.runtime.first.Signals(), public)

        def step(m, name, ok=True, **args):
            queue[m] = name, args
            for _ in range(12):
                rt.select_next()
                o = rt.step()
                if o["worker_id"] == m:
                    res = o.get("response") or {}
                    assert (
                        res.get("ok") is ok and (o.get("decision") or {}).get("action") == name
                    ), (m, name, o.get("status"), o.get("reason"), res.get("error"))
                    return res["result" if ok else "error"], o
            raise AssertionError(m)

        def physical_text(m):
            return "\n".join(
                v.get("content") or ""
                for v in wires[m]["messages"]
                if v["role"] in {"user", "tool"}
            )

        if started:
            step(A, "replace_file", path="sample.py", old="value = 1", new="value = 2")
            step(A, "run_tests")
            fixed, _ = step(
                A, "fix_patch", task_ids=["work_root"], message="Exact published candidate"
            )
            pid = fixed["patch_id"]
            ask = dict(
                blocker="I need access to run the targeted check on the owner's version.",
                needed_change="Assign independent review of the published candidate.",
                expected_product="A public test receipt.",
            )
            _, out = step(
                B,
                "send_message",
                recipient=contract.core.OSA,
                task_id="work_root",
                organization_request=ask,
            )
            state = policy.public_state(w, rt, observer.fold(Events().observe(4, out)), "O-DYNAMIC")
            key = next(
                k
                for k, c in state["candidates"].items()
                if c["producer"] == B
                and any(
                    o["operation"] == "VERIFY" and o["task"] == "work_root" for o in c["operations"]
                )
            )
            choice = decision(
                "Check the published candidate.", key, pid, "open_patch_review", "validation"
            )
            assert policy.apply(w, rt, state, choice)["status"] == "CHANGE"
            step(B, "open_patch_review", patch_id=pid)
            selected, _ = step(
                B, "run_patch_review_tests", patch_id=pid, selection={"kind": "full"}
            )
            assert (
                selected["matches_delivery_candidate"]
                and selected["versioned_test"]["source_reference"]
                != w.org_current_identity(B)["source_reference"]
            )
            request = {
                **ask,
                "needed_change": "Assign a new test file.",
                "file_scope": {"worker": B, "paths": ["test_independent.py"]},
            }
            _, out = step(
                B,
                "send_message",
                recipient=contract.core.OSA,
                task_id="work_root",
                organization_request=request,
            )
            state = policy.public_state(w, rt, observer.fold(Events().observe(8, out)), "O-DYNAMIC")
            key = next(
                k
                for k, c in state["candidates"].items()
                if c["operations"][0]["operation"] == "SCOPE_WORK"
            )
            assert policy.apply(w, rt, state, decision("Design a test.", key))["status"] == "CHANGE"
            step(
                B,
                "create_file",
                path="test_independent.py",
                text="def test_counterexample():\n    assert 1 + 1 == 2\n",
            )
            assert (
                w.dynamic()["work"]["work_root"]["authors"] == [A] and w._patch(pid)["author"] == A
            )
            return dict(
                authored_parent_preserved=True,
                original_patch=pid,
                reviewer_ran_on_exact_published_version=True,
                private_workspace_remained_distinct=True,
                typed_requested_file_created="test_independent.py",
            )

        # Scoped work channel approvals expose the actual triggering message only to the strategy.
        content = (
            "Access request. "
            + "details " * 115
            + " Distinguish both the public entry and the boundary."
        )
        pending, o = step(B, "send_message", recipient=A, task_id="work_root", body=content)
        assert not pending["delivered"]
        trigger = Events().observe(1, o)
        state = policy.public_state(w, rt, observer.fold(trigger), "O-DYNAMIC")
        packet = policy.packet(state)
        assert (
            trigger["task"] == "work_root"
            and packet["project"]["triggering_channel_message"]["content"] == content
        )
        next_action = "Exercise the public fixture and keep its receipt for the owner."
        keep = decision(next_action)
        assert policy.apply(w, rt, state, keep)["status"] == "KEEP"
        assert policy.apply(w, rt, state, keep)["status"] == "KEEP"
        step(A, "list_files")
        assert next_action in physical_text(A) and content not in physical_text(A)
        assert w.audit_state()["patch_journal"][state["decision_key"]]["advice_presented"]

        # Ordinary, mutually confirmed file work is observed; only activating an offered graph change grants rights.
        step(
            A,
            "send_message",
            recipient=B,
            task_id="root_goal",
            body="Please take sample.py. I will handle the integration.",
        )
        reply = (
            "I will edit sample.py. "
            + "context " * 100
            + "Compare against both alternate behaviors."
        )
        ack, outcome = step(B, "send_message", recipient=A, task_id="root_goal", body=reply)
        assert ack["strategy_request"]["file_scope"]["paths"] == ["sample.py"]
        assert not w._editable_packages(B)
        step(A, "list_files")
        assert reply in physical_text(A)
        assert (
            sum(
                ack["message_sequence"] in v["messages"]
                for v in w.audit_state()["request_presentations"].values()
            )
            == 1
        )
        request = ack["strategy_request"]
        trigger = Events().observe(2, outcome)
        state = policy.public_state(w, rt, observer.fold(trigger), "O-DYNAMIC")
        key, candidate = next(
            (k, c)
            for k, c in state["candidates"].items()
            if any(o["operation"] == "SCOPE_WORK" for o in c["operations"])
        )
        grant = candidate["operations"][0]
        assert grant["request"] == request["id"]
        bound = policy.packet(state)["choices"][key]["first_steps"]
        assert any("work_root" in x["sources"] and "begin_work" in x["tools"] for x in bound)
        choice = decision(next_action, key)
        assert policy.apply(w, rt, state, choice)["status"] == "CHANGE"
        assert policy.apply(w, rt, state, choice)["status"] == "CHANGE"
        pkg = grant["package"]
        assert w._task("work_root")["owner"] == A and w._editable_packages(B) == [pkg]
        step(B, "begin_work", task_id=pkg)
        schemas = {t["function"]["name"]: t["function"]["parameters"] for t in wires[B]["tools"]}
        assert "replace_file" in schemas and not Draft202012Validator(
            schemas["dynamic_status"]
        ).is_valid({"view": "checklist", "task_id": pkg})
        bad, _ = step(B, "write_file", ok=False, path="test_sample.py", text="new = 42\n")
        assert bad["rejection"]["code"] == "outside_file_scope"
        bad, _ = step(B, "rename_file", ok=False, path="sample.py", new_path="other.py")
        assert bad["rejection"]["code"] == "outside_file_scope"
        bad, _ = step(A, "write_file", ok=False, path="sample.py", text="value = 99\n")
        assert bad["rejection"]["code"] == "file_scope_reserved"
        step(B, "replace_file", path="sample.py", old="value = 1", new="value = 2")
        result, _ = step(B, "run_tests")
        seq = result["versioned_test"]["test_sequence"]
        claim, _ = step(
            B,
            "record_public_check",
            requirement_id="behavior",
            public_input="value",
            expected_result="2",
            test_sequence=seq,
        )
        assert claim["versioned_test"]["semantic_status"] == "VERIFIED_FOR_RECORDED_CLAIM", claim
        unbound, _ = step(
            B,
            "record_public_check",
            requirement_id="regression",
            public_input="value",
            expected_result="2",
            test_sequence=seq,
        )
        assert (
            unbound["check_status"] == "matched_check_passed"
            and not unbound["versioned_test"]["requirement_claims"][-1]["oracle_verified"]
        )
        patch, _ = step(B, "fix_patch", task_ids=[pkg], message="Publish the tested change")
        step(B, "complete_work", task_id=pkg, patch_id=patch["patch_id"])
        delivery, _ = step(
            B,
            "handoff_patch",
            patch_id=patch["patch_id"],
            to_member=A,
            message="Please use this version.",
        )
        assert delivery.get("handoff_sequence")
        step(A, "integrate_patch", patch_id=patch["patch_id"])
        assert w._bundle(A)[2]["files"]["sample.py"] == "value = 2\n"
        step(A, "run_tests")
        submitted, _ = step(
            A, "submit_integration", message="Submit the adopted and tested contribution"
        )
        assert submitted.get("delivery_id") and not w.dynamic()["work"]["work_root"]["authors"]
        return dict(
            original_owner=A,
            assigned_worker=B,
            paths=grant["paths"],
            changed_path="sample.py",
            denied_outside_write=True,
            denied_cross_scope_rename=True,
            overlapping_owner_blocked=True,
            patch=patch["patch_id"],
            handed_off=delivery["handoff_sequence"],
            integrated=True,
            submitted=submitted["delivery_id"],
            signer_code_authorship_invented=False,
            conditional_keep_reached_next_request=True,
            original_peer_text_reached_next_request=True,
            pending_channel_trigger_contained_full_routing_evidence=True,
            public_claim=claim["check_status"],
            hypothesis_status=unbound["check_status"],
            duplicate_activation_preserved=True,
        )

    return clone_function(fixture.exercise, {**vars(fixture), "install": contract.install})(
        root, graph_control=scene, scripted_action=scripted, execution_factory=contract.Execution
    )


def replay():
    source = ROOT / "artifacts/osa-gap3-v267/trajectory-audit.json"
    cases = json.loads(source.read_bytes())["cases"]
    result = {}
    for case in cases:
        ep = (ROOT / case["source_receipts"][0]["path"]).parent
        boundary = json.loads((ep / "boundary.json").read_bytes())["outcomes"]
        w = object.__new__(contract.World)
        w.store = Store(ep / "prepared/world")
        w.state = w.store.load()
        w.review_risks = []
        w.bundle_cache = BundleCache()
        # All replay changes stay in the loaded state. Never save or reopen the archived run for writing.
        w.restore_evidence()
        r = {}
        if case["task"].startswith("mwaskom"):
            failures = w.final_validation(A)["still_failing_public_cases"]["count"]
            assert failures == 74
            r["earlier_named_failures_retained_after_narrow_green"] = failures
        if case["task"].startswith(("django", "mwaskom")):
            a, b = (7, 14) if case["task"].startswith("django") else (9, 18)
            _, _, base = w._bundle(B, baseline=True)
            offer = boundary[a - 1]["decision"]["arguments"]["body"]
            reply = boundary[b - 1]["decision"]["arguments"]["body"]
            named = scope.committed_files(reply, base["files"])
            overlap, allocated = scope.offered_files(offer, named, base["files"])
            expected = (
                "django/db/backends/sqlite3/operations.py" if a == 7 else "seaborn/_core/plot.py"
            )
            assert allocated and expected in named
            confirmed = b
            if a == 7:
                assert not overlap
                confirmed = 17
                overlap, _ = scope.offered_files(
                    boundary[16]["decision"]["arguments"]["body"], named, base["files"]
                )
            assert expected in overlap
            r["file_assignment"] = {"noticed_at": b, "confirmed_at": confirmed, "file": expected}
        for msg in case["messages"]:
            if msg["first_specific_fragment_in_incoming"]:
                body = boundary[msg["step"] - 1]["decision"]["arguments"]["body"]
                # Only message events actually delivered to this recipient may be presented.
                from proworksim.software_work_notices import pending

                w.audit_state()["presented_messages"] = {msg["recipient"]: msg["receipt"] - 1}
                incoming, _ = pending(w, msg["recipient"])
                assert next(x["text"] for x in incoming if x["sequence"] == msg["receipt"]) == body
                r["diagnostic_chars_available_in_first_request"] = len(body)
        r["tests"] = []
        for t in case["tests"]:
            event = w.state["software_events"][t["sequence"] - 1]
            files = w._bundle(t["actor"], reference=event["source_reference"])[2]["files"]
            nodes = checks.node_outcomes(event, files)
            paths = w._test_paths(t["actor"], event)
            r["tests"].append(
                dict(
                    step=t["step"],
                    paths=paths,
                    named_cases=len(nodes),
                    declared_claims=len(t["final_bound_claims"]),
                )
            )
        if case["task"].startswith("django"):
            args = deepcopy(boundary[51]["decision"]["arguments"])
            args.update(requirement_id="scope_1", check_path="tests/backends/tests.py")
            assert w._check_arguments(B, args)["check_path"] == args["check_path"]
            signal = Events().observe(
                48, boundary[47], dict(observe_authority=True, graph_version=0, owned_packages=[])
            )
            assert signal["type"] == "workload" and signal["owner"] == A
            terminal = case["terminal"]
            rt = object.__new__(contract.Runtime)
            rt.prepared = SimpleNamespace(world=w)
            rt.stopped, rt.work_ended, rt.waiting = set(), set(), {}
            rt.labels = [A, B]
            rt.roles = {A: {"opportunities": 46}, B: {"opportunities": 38}}
            rt.schedule = SimpleNamespace(choose=lambda active: {"member": next(iter(active))})
            rt.sync_members = lambda: None
            rt.team_budget = SimpleNamespace(
                snapshot=lambda: dict(
                    available_tokens=terminal["remaining_after_83"],
                    remaining_attempts=10,
                    remaining_decisions=10,
                )
            )
            assert rt.select_next()["member"] == A
            assert rt.strategy_allowance() == terminal["remaining_after_83"] - contract.CALL_BOUND
            assert terminal["remaining_after_83"] >= terminal["refusals"][A]["token_reservation"]
            r.update(
                ownership_blocker_at=48,
                corrected_receipt_path=args["check_path"],
                closeout_remaining=terminal["remaining_after_83"],
                next_actor=A,
                actual_signer_reservation=terminal["refusals"][A]["token_reservation"],
                maximum_strategy_tokens_before_signer=rt.strategy_allowance(),
            )
            rt.roles[A]["opportunities"] += 1
            assert rt.closing_tree() is None
        r["controller_fallbacks"] = 0
        r["previously_unusable_draft_pairs_removed"] = 0
        for d in case["decisions"]:
            loc = ep / "decisions" / f"{d['step']:04d}"
            state = json.loads((loc / "state.json").read_bytes())
            trace = json.loads((loc / "assessment.json").read_bytes())
            p = policy.packet(state)
            if d["controller_fallback"]:
                r["controller_fallbacks"] += 1
                assert (
                    policy.decision_provenance(trace, state["candidates"])["disposition_source"] == "controller_fallback"
                )
                seq = d["attempts"][0]
                first = seq.get("first")
                source_id = seq.get("source")
                if seq.get("accepted_by_compiler") is False:
                    r["previously_unusable_draft_pairs_removed"] += 1
                    assert not any(
                        first in x["tools"] and source_id in x["sources"]
                        for x in p["choices"][seq["choice"]]["first_steps"]
                    )
        result[case["task"]] = r
    return result


def django_frontend(folder):
    entry = folder / "public-test-execution.py"
    entry.write_bytes((ROOT / "tools/public_test_execution_v175.py").read_bytes())
    (folder / "public-test-evidence.py").write_bytes(
        managed.Actor.public_unittest_observer(
            (ROOT / "tools/public_test_evidence_v175.py").read_bytes()
        )
    )
    spec = importlib.util.spec_from_file_location("current_public_test_runner", entry)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    paths = folder / "tests"
    paths.mkdir()
    source = "import unittest\nclass Cases(unittest.TestCase):\n def test_right(self): self.assertEqual(1,1)\n def test_wrong(self): self.assertEqual(1,2)\n @unittest.skip('hold')\n def test_skip(self): pass\n"
    (paths / "sample_checks.py").write_text(source)
    (paths / "runtests.py").write_text(
        "import unittest\nfrom sample_checks import Cases\nr=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))\nraise SystemExit(int(not r.wasSuccessful()))\n"
    )
    raw = runner.execute_public_entry(
        {"argv": [shutil.which("python3"), "tests/runtests.py", "--noinput", "--parallel", "1"]},
        root=folder,
        environment={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
        timeout_seconds=30,
    )
    event = dict(
        kind="test",
        executed=True,
        source_reference={"object_id": "fixture", "version_id": "v1"},
        public_execution={"execution": raw},
    )
    nodes = checks.node_outcomes(event, {"tests/sample_checks.py": source})
    assert raw["counts"]["passed"] == raw["counts"]["failed"] == raw["counts"]["skipped"] == 1, (
        raw["counts"],
        raw["output"][-1500:],
    )
    assert nodes == {
        "tests/sample_checks.py::sample_checks.Cases.test_right": "passed",
        "tests/sample_checks.py::sample_checks.Cases.test_wrong": "failed",
    }
    files = {"tests/sample_checks.py": source}

    def bound(rid, expected):
        return checks.behavior_claim(
            event,
            files,
            dict(
                requirement_id=rid,
                public_input="1",
                expected_result=expected,
                check_path="tests/sample_checks.py",
            ),
            {rid: "assert 1 == " + expected},
            [],
        )

    bad = bound("example", "2")
    assert bad["check_status"] == "matched_check_failed" and not bad["oracle_verified"]
    assert not checks.node_outcomes(
        {**event, "public_execution": {"execution": {**raw, "hidden_evaluator": True}}}, files
    )
    return {
        "counts": raw["counts"],
        "named_cases": nodes,
        "observer_sha256": raw["test_evidence"]["observer_sha256"],
        "failed_literal_check": bad["check_status"],
    }


def progress_controls():
    observer = Events()
    work = dict(
        observe_authority=True,
        owned_packages=[],
        graph_version=0,
        task="work_root",
        source={"version_id": "v1"},
    )

    def search(step, query):
        outcome = dict(
            worker_id=B,
            decision={"action": "search_file", "arguments": {"path": "module.py", "text": query}},
            response={
                "ok": True,
                "command_id": "cmd-" + str(step),
                "result": {"source_reference": work["source"]},
            },
        )
        return observer.observe(step, outcome, work)

    assert all(search(i, q) is None for i, q in enumerate(("x", "y", "z"), 1))
    assert search(4, "x") is None
    event = search(5, "x")
    assert event["type"] == "stalled" and len(event["inspections"]) == 3
    assert search(6, "x") is None
    return {
        "distinct_reads_triggered": False,
        "identical_unowned_reads": 3,
        "repeat_notification_suppressed": True,
    }


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run = sdk(Path(tmp))
    with TemporaryDirectory() as tmp:
        authored = sdk(Path(tmp), started=True)
    with TemporaryDirectory() as tmp:
        django = django_frontend(Path(tmp))
    evidence = dict(
        contract_revision=contract.VERSION,
        external_model_calls=0,
        official_rescores=0,
        sdk=run,
        active_package=authored,
        historical=replay(),
        unittest_frontend=django,
        progress_observer=progress_controls(),
    )
    out = ROOT / "artifacts/osa-coordination-v268/regression.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    print(out)
