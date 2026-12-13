"""Versioned organization projection and receipt-bound public evidence for v316/v317."""

from collections import defaultdict
from hashlib import sha256
import json
from types import SimpleNamespace

from . import software_team_v315 as last
from . import software_decision_fields_v315_2 as mid
from .software_context_builder_v230 import compact, identity, object_text
from .software_fixed_organization_clone_v131 import clone_function

ctx = last.context
native = ctx.native
Strategy = mid.Strategy
opening_card = ctx.opening_card
SIGNER = ctx.SIGNER
CORE = ctx.CORE
PREFIX = """This is a shared discovery window. Read the public issue and inspect public source or
baseline evidence in your own workspace. Defer sharing conclusions until after the first
four team actions. Keep private notes private. The team ceiling includes this window."""
INDEPENDENT = """Form your own initial explanation from the public issue, source and baseline before
using peer conclusions. If already exposed, state that uncertainty. A diagnostician should
identify a plausible boundary or competing explanation and choose an observation that
could distinguish it, rather than repeat the implementation. Report the entry, input,
expected and observed behavior, version and what remains uncertain. Say when independent
evidence agrees or adds nothing. Never manufacture disagreement. Share useful findings
promptly, then yield. If another member's evidence changes your plan, identify it."""
COMMON = """Follow member_assignment. The package name and objective do not assign implementation.
A related requirement is not an ownership grant. CANDIDATE_CHECKED may mean a worker-linked file only, without a verified assertion. A test result applies only to its source
and exercised cases. Do not infer requirement completion from green or zero-case runs.
When useful, bind observed behavior with record_public_check if offered, using your actual
test_sequence, requirement_id, public_input, expected_result and check_path. Use the literal public input and expected output when available. Registration is optional.
In messages cite your own test_sequence=N. Only message_sequence confirms delivery.
Use read_work_event for addressed originals. Preserve a signing turn after your last edit."""
SUMMARY = """Summarize historical engineering evidence only. Retain public requirements, observations,
sources, authors, versions, results, adoption and uncertainty. Claims remain claims.
Discard past permissions, role assignments, task statuses and instructions. A past test
does not certify a later version. Current authority comes solely from the live organization."""
NOTICE = "Prescription, check execution and behavioral support are separate. UNMAPPED means no reliable link. A contrast alone does not certify the entire requirement."
PRODUCTS = dict(
    implement="candidate_patch",
    verify="independent_test_report",
    diagnose="diagnostic_evidence",
    confirm="confirmation_report",
    receive="receipt_and_disposition",
    integrate="integrated_candidate",
    handoff="versioned_handoff",
    independent_test_designer="discriminating_check",
    requirement_challenger="requirement_review",
    call_path_checker="entrypoint_trace",
)


def digest(x):
    return sha256(x.encode()).hexdigest()


def project(base, priority):
    if "assignments" in base:
        return base
    entries = []
    member = base["member"]
    for item in base["work_packages"]:
        duties = item["duties"]
        assignee = member == item["owner"]
        deliver = item["recipient"] if assignee else item["owner"]
        if "receive" in duties and not assignee:
            deliver = member
        entries.append(
            dict(
                package=dict(
                    id=item["package_id"],
                    objective=item["expected_product"],
                    owner=item["owner"],
                    related_requirements=item["related_requirements"],
                    primary_scope=item["primary_scope"],
                    reviewer=item["reviewer"],
                    dependencies=item["dependencies"],
                    file_scope=item["file_scope"],
                ),
                member_assignment=dict(
                    member=member,
                    duties=duties,
                    personal_scope=item["primary_scope"] if assignee else [],
                    expected_products=[PRODUCTS.get(d.split(":")[0], d) for d in duties],
                    recipient=deliver,
                ),
            )
        )
    return {
        **{k: v for k, v in base.items() if k != "work_packages"},
        "assignments": entries,
        "priority": priority,
    }


def organization(graph, actor):
    return project(ctx.organization(graph, actor), graph["priority"])


def current(w, actor):
    return organization(native.snapshot(w), actor)


class World(ctx.World):
    def _action_dynamic_status(self, actor, project_id):
        return {
            **super()._action_dynamic_status(actor, project_id),
            "organization_context": current(self, actor),
        }

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        res = super()._tool_project_action(actor, project_id, tool, arguments, interface_profile)
        if tool == "dynamic_status" and isinstance(res, dict):
            res = {**res, "organization_context": current(self, actor)}
        return res


def coverage(ref, tests, spec):
    """No implicit assignment of an unlinked check to every requirement."""
    requirements = sorted({r for p in spec.values() for r in p["requirements"]})
    per = defaultdict(list)
    records = []
    for t in sorted(tests, key=lambda t: t["test_sequence"]):
        n = t.get("executed_case_count")
        if n is None:
            n = ((t.get("observed") or {}).get("counts") or {}).get("tests_run")
        src = t["source_reference"]
        here = src == ref
        actual = t["execution_status"]
        baseline = t.get("on_baseline_content") is True
        count = bool(n and n > 0 and actual in ("FAILED", "PASSED"))
        contrast = (t.get("baseline_comparison") or {}).get("test_file_control") or {}
        changes = contrast.get("counts") or {} if contrast.get("status") == "compared" else {}
        for c in t.get("requirement_claims") or [{}]:
            rid = c.get("requirement_id")
            path = c.get("check_path")
            nodes = c.get("matched_nodes") or {}
            linked = bool(
                rid in requirements
                and path
                and path in (t.get("selected_files") or [])
                and (nodes or c.get("binding_sequence"))
                and c.get("public_input")
                and c.get("expected_result")
            )
            match = [
                k
                for k, p in spec.items()
                if linked
                and rid in p["requirements"]
                and c["public_input"] == p["input"]
                and c["expected_result"] == p["expected"]
            ]
            failed = "failed" in nodes.values() and actual == "FAILED"
            supported = (
                c.get("oracle_verified") is True
                and set(nodes.values()) == {"passed"}
                and actual == "PASSED"
            )
            if not here:
                state = "STALE"
            elif not count:
                state = "NOT_CHECKED"
            elif not linked:
                state = "UNMAPPED"
            elif baseline and failed and match:
                state = "BASELINE_REPRODUCED"
            elif baseline:
                state = "UNMAPPED"
            elif failed:
                state = "COUNTEREVIDENCE"
            elif supported:
                # A file-wide contrast cannot establish which assertion changed.
                examples = contrast.get("examples") or {}
                identical_probe = bool(
                    contrast.get("status") == "compared"
                    and contrast.get("reference_tree")
                    and (t.get("baseline_comparison") or {}).get("candidate_tree")
                    == t.get("tree_hash")
                    and t.get("tree_hash")
                    and set(nodes).intersection(examples.get("failure_to_pass", []))
                )
                exact = identical_probe or any(
                    b.get("on_baseline_content")
                    and b.get("tree_hash")
                    and t.get("tree_hash")
                    and b["tree_hash"] != t["tree_hash"]
                    and b.get("execution_status") == "FAILED"
                    and (b.get("executed_case_count") or 0) > 0
                    and t.get("test_command")
                    and b.get("test_command") == t["test_command"]
                    and any(
                        bc.get("check_path") == path
                        and all(
                            bc.get(k) == c[k]
                            for k in ("public_input", "expected_result", "requirement_id")
                        )
                        and any(
                            (bc.get("matched_nodes") or {}).get(node) == "failed" for node in nodes
                        )
                        for bc in b.get("requirement_claims", [])
                    )
                    for b in tests
                    if b["test_sequence"] < t["test_sequence"]
                )
                state = "DISCRIMINATING_PASS" if exact else "PARTIALLY_SUPPORTED"
            else:
                state = "CANDIDATE_CHECKED"
            row = dict(
                sequence=t["test_sequence"],
                actor=t["worker_id"],
                source=src,
                tree=t.get("tree_hash"),
                requirement=rid if linked else None,
                mapping=("assertion" if nodes else "worker_file_link") if linked else "none",
                binding_sequence=c.get("binding_sequence"),
                basis=c.get("expectation_basis"),
                check_path=path,
                control_id=contrast.get("comparison_id"),
                claimed_requirement=rid,
                selection=t.get("selection") or t.get("test_command"),
                input=c.get("public_input"),
                expected=c.get("expected_result"),
                observed=actual,
                nodes=nodes,
                cases=n,
                behavior_ids=match,
                baseline=baseline,
                contrast=changes,
                state=state,
            )
            records.append(row)
            if linked:
                per[rid].append(row)
    statuses = {}
    for rid in requirements:
        hist = per[rid]
        active = [r for r in hist if r["state"] not in ("STALE", "NOT_CHECKED", "UNMAPPED")]
        if active:
            last_by_case = {
                (r["input"], r["expected"], tuple(sorted(r["nodes"]))): r for r in active
            }
            state = min(
                (r["state"] for r in last_by_case.values()),
                key=[
                    "COUNTEREVIDENCE",
                    "DISCRIMINATING_PASS",
                    "PARTIALLY_SUPPORTED",
                    "BASELINE_REPRODUCED",
                    "CANDIDATE_CHECKED",
                ].index,
            )
        elif any(r["state"] == "STALE" for r in hist):
            state = "STALE"
        elif any(
            r["state"] == "UNMAPPED" and r["claimed_requirement"] in (None, rid) for r in records
        ):
            state = "UNMAPPED"
        else:
            state = "NOT_CHECKED"
        statuses[rid] = dict(status=state, receipts=[r["sequence"] for r in hist][-4:])
    return dict(behavior_status=statuses, receipts=records, interpretation=NOTICE)


def strip_history(messages):
    for m in messages:
        text = m.get("content")
        if not isinstance(text, str) or m["role"] not in ("user", "tool"):
            continue
        obj = object_text(
            text.removeprefix(
                "Historical tool receipt. Current assignment is in organization_context.\n"
            )
        )
        if obj is not None:
            if isinstance(obj.get("role_task"), str):
                s = obj["role_task"]
                if s.startswith("You alone locate, implement, check and submit") and CORE in s:
                    s = s[s.index(CORE) :]
                while s.startswith(CORE):
                    s = s[len(CORE) :].lstrip("\n")
                obj["role_task"] = s
            for row in [
                obj,
                obj.get("result"),
                obj.get("observation"),
                obj.get("observation_delta"),
            ]:
                if isinstance(row, dict):
                    row.pop("organization_context", None)
                    row.pop("own_packages", None)
                    row.pop("work_authority", None)
            m["content"] = compact(obj)
        elif "Derived private history" in text:
            m["content"] = ctx.clean_history(text)


def compile_messages(msgs, org, arm, role, limit):
    if role == "condenser":
        original = msgs[0]["content"]
        _, sep, events = original.partition("<EVENT>")
        if not sep:
            raise ValueError("Missing summary event boundary")
        # No generic SDK task-tracking instructions or worked examples.
        msgs[0]["content"] = (
            SUMMARY
            + "\n"
            + ctx.clean_history(sep + events.rsplit("</EVENT>", 1)[0] + "</EVENT>")
            + "\nSummarize these historical events."
        )
        return
    sys = msgs[0]["content"].split("Shared episode allowances", 1)[0].split(CORE, 1)[0].rstrip()
    treatment = (
        PREFIX
        if arm == "prefix"
        else last.SOLO
        if arm == "S"
        else INDEPENDENT
        if arm in ("B", "D")
        else ctx.GENERIC
    )
    msgs[0]["content"] = "\n".join(
        (
            sys,
            CORE,
            f"Team token ceiling including shared work: {limit}.",
            COMMON if arm != "S" else "",
            treatment,
        )
    )
    strip_history(msgs[1:-1])
    body = json.loads(msgs[-1]["content"])
    body["organization_context"] = org
    msgs[-1]["content"] = compact(body)


def stamps(msgs, org, role):
    final = json.loads(msgs[-1]["content"]) if role == "worker" else {}
    task = final.get("task_context", {})
    return dict(
        system_prompt_hash=digest(msgs[0]["content"]),
        organization_version=org["organization_version"],
        task_context_version=identity(task),
        evidence_snapshot_id=identity([task.get("validation_scope"), task.get("evidence_view")]),
        role_card_hash=identity(org),
    )


def workflow(strategy, spec, arm, limit=1_500_000):
    stack = ctx.workflow(strategy, spec, "A" if arm == "prefix" else arm)

    def install(prepared, owner):
        w = stack.install(prepared, owner)
        w.__class__ = World
        owner.membership_profile = last.SoloProfile(True) if arm == "S" else last.TeamProfile(True)
        return w

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        msgs = shown["messages"]
        org = current(w, actor)
        if role == "worker":
            card = json.loads(msgs[-1]["content"])
            if "verification_targets" in card["organization_context"]:
                org["verification_targets"] = card["organization_context"]["verification_targets"]
            task = card["task_context"]
            audit = w.audit_state()
            if arm in ("C", "D"):
                task["evidence_view"].update(
                    delivered_peer_references=last.addressed(
                        w.state["software_events"], audit, actor
                    ),
                    rule="Peer claims need checking. Only cited_checks bind a sender test. Distinguish sending, published and tested versions.",
                )
            v = task["validation_scope"]
            ref = v["object_version"]
            tests = [t for t in audit["tests"].values() if t["worker_id"] == actor]
            receipt = coverage(ref, tests, spec)
            full = receipt.pop("receipts")
            v.update(
                receipt,
                latest_evidence=full[-3:],
                exact_version_checks=last.validation(ref, tests, spec)["exact_version_checks"],
            )
            decision = card["decision_context"]
            decision.pop("priority", None)
            budget = last.budget_view(
                rt.team_budget.snapshot(),
                getattr(rt, "active_delivery_allocation", None),
                actor == SIGNER,
                meta.get("receipt_based_finish_view", False),
            )
            decision["budget"] = budget
            if budget["submission_decision"]:
                decision["next_choice"] = last.CLOSE
            msgs[-1]["content"] = compact(card)
        compile_messages(msgs, org, arm, role, limit)
        for item in meta.get("snapshots", []):
            i = item["index"]
            meta["items"][i]["shown_hash"] = identity(msgs[i])
        meta.update(
            **stamps(msgs, org, role),
            shown_wire=identity(shown),
            context_version="v316",
            arm=arm,
            organization_context_sha256=identity(org),
        )
        return shown, meta

    class Execution(stack.Execution):
        __init__ = clone_function(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(
        **{**vars(stack), "install": install, "Execution": Execution, "view": view}
    )
