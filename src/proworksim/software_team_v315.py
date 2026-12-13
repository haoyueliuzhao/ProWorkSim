"""Common worker interface for the v315 full-task organizational comparison."""

import json
import re
from types import SimpleNamespace

from . import software_organization_context_v313 as context
from .software_context_builder_v230 import compact, identity
from .software_fixed_organization_clone_v131 import clone_function

previous = context.previous
SIGNER = context.SIGNER
BOUND = previous.CALL_BOUND
CHECK = """Before changing code, identify the user entry, input and observable expectation from public
sources. Where feasible use a probe that could falsify the fix and a compatibility check.
Passing the same cases on both versions is regression evidence only. A shared failure needs
interpretation. Do not treat a zero-case run as a check. Do not change expected values to fit code.
A package's expected_product is its overall goal. Follow your own duties. If you own both
implementation and diagnosis, report self-checks as such. Send useful evidence early.
Only a message_sequence confirms a sent message. A pending channel_request is not delivery.
Use an existing authorized channel when available. In a message body cite your own actual receipt as test_sequence=N (replace N with its number).
For source-only findings give a path and observation. fixed_reference is only for published
patches/deliveries. Use read_work_event(sequence) for an addressed original message.
Only member_001 submits. Preserve a signer turn after a repair. Optional checks and speculative
concerns do not require another turn. Skip administrative steps when ready to submit."""
SOLO = """You are the sole worker and signer. Check the public issue yourself and submit the
candidate directly. Before editing identify the entry, input and public expected result.
Where feasible use a discriminating probe and a compatibility check. Passing on both versions
does not establish a fix. Zero cases provide no evidence. Keep a turn for submission."""
CLOSE = """This may be your last funded decision. If the current change is your best candidate,
submit_integration({}) now. Continue only for a concrete material problem worth risking
non-delivery. A message, publication, test or status query does not submit."""
CITE = re.compile(r"\btest[_ ]sequence\s*(?:[:=#]\s*)?(\d{1,10})\b", re.I)


def addressed(events, audit, actor):
    """Index only messages already addressed to this actor, never select a test by recency."""
    entries = []
    for event in reversed(events):
        if event.get("kind") != "work_message" or event.get("recipient") != actor:
            continue
        seq, sender = event["sequence"], event["actor_id"]
        if sender == actor:
            continue
        finding = audit.get("peer_findings", {}).get(str(seq)) or {}
        body = event.get("body") or ""
        item = dict(
            sequence=seq,
            sender=sender,
            package=event.get("task_id"),
            message_lookup={"read_work_event": {"sequence": seq}},
            claim_excerpt=body[:220],
            cited_checks=[],
            unbound_test_ids=[],
        )
        if event.get("fixed_reference"):
            item["published_reference"] = event["fixed_reference"]
        if (finding.get("sender"), finding.get("recipient")) == (sender, actor):
            item["version_when_sent"] = finding.get("sender_version")
        for n in list(dict.fromkeys(map(int, CITE.findall(body))))[:3]:
            t = audit["tests"].get(str(n))
            if not t or n >= seq or t["worker_id"] != sender or t["test_sequence"] != n:
                item["unbound_test_ids"].append(n)
                continue
            item["cited_checks"].append(
                dict(
                    test_sequence=n,
                    tested_version=t["source_reference"],
                    status=t["execution_status"],
                    cases=t.get("executed_case_count"),
                )
            )
        entries.append(item)
        if len(entries) == 3:
            break
    return entries[::-1]


def validation(ref, tests, spec):
    here = sorted(
        [t for t in tests if t["source_reference"] == ref], key=lambda t: t["test_sequence"]
    )
    results = []
    for t in here[-3:]:
        comparison = t.get("baseline_comparison") or {}
        control = comparison.get("test_file_control") or {}
        count = t.get("executed_case_count")
        if count is None:
            count = ((t.get("observed") or {}).get("counts") or {}).get("tests_run")
        counts = control.get("counts", {}) if control.get("status") == "compared" else {}
        matched = [
            b["test_sequence"]
            for b in tests
            if b.get("on_baseline_content")
            and b.get("tree_hash") != t.get("tree_hash")
            and t.get("test_command")
            and b.get("test_command") == t["test_command"]
            and b["execution_status"] == "PASSED"
            and b.get("executed_case_count")
            and t.get("named_outcomes_digest")
            and b.get("named_outcomes_digest") == t["named_outcomes_digest"]
        ]
        flags = []
        if not count or t["execution_status"] == "NOT_EXECUTED":
            flags.append("no_confirmed_cases")
        elif t.get("on_baseline_content"):
            flags.append("baseline_only")
        else:
            flags.extend(
                k
                for k in (
                    "failure_to_pass",
                    "pass_to_failure",
                    "same_observed_failure",
                    "both_fail",
                    "passes_on_both",
                )
                if counts.get(k)
            )
            if matched and t["execution_status"] == "PASSED":
                flags.append("same_named_outcomes_as_baseline")
            if not flags:
                flags.append("no_matched_contrast")
        results.append(
            dict(
                sequence=t["test_sequence"],
                cases=count,
                contrast=flags,
                control_counts=counts,
                matching_baseline=matched[-1:],
                status=t["execution_status"],
            )
        )
    coverage = previous.shared.coverage(spec, ref, here)
    return dict(
        exact_version_checks=results,
        behavior_status=coverage["requirements"],
        interpretation="Contrasts describe exercised cases only. UNVERIFIED includes missing or unrecognized mappings. Unmapped does not mean incorrect. No check blocks submission.",
    )


def budget_view(budget, allocation, signer, closing):
    available = budget["available_tokens"]
    held = (allocation or {}).get("held_for_later", 0)
    total = (allocation or {}).get("available", available)
    return dict(
        team_before_current_request=total,
        protected_later_tokens=held,
        available_this_turn=available,
        conservative_request_bound=BOUND,
        submission_decision=bool(signer and (closing or total <= 2 * BOUND)),
        later_call_guaranteed=False,
    )


class Runtime(previous.live.finish.Runtime):
    def delivery_window(self, budget):
        native = super().delivery_window(budget)
        if native or budget["available_tokens"] > 2 * BOUND:
            return native
        w = self.prepared.world
        if (
            SIGNER in w.available_workers()
            and SIGNER not in self.stopped
            and SIGNER not in self.work_ended
            and not w.protocol()["terminal"]
            and w.candidate_summary(SIGNER)["changed_paths"]
        ):
            return SIGNER, BOUND
        return None

    def strategy_allowance(self):
        budget = self.team_budget.snapshot()
        if self.delivery_window(budget):
            return max(0, budget["available_tokens"] - BOUND)
        return super().strategy_allowance()


class TeamProfile(previous.live.finish.Profile):
    runtime_type = Runtime


class SoloProfile(previous.single.Profile):
    runtime_type = Runtime


def workflow(strategy, spec):
    solo = strategy.solo
    stack = context.workflow(strategy, spec, "S" if solo else "D")

    def install(prepared, owner):
        w = stack.install(prepared, owner)
        owner.membership_profile = SoloProfile(True) if solo else TeamProfile(True)
        return w

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        if role == "worker":
            messages = shown["messages"]
            messages[0]["content"] += "\n" + (SOLO if solo else CHECK)
            card = json.loads(messages[-1]["content"])
            task = card["task_context"]
            audit = w.audit_state()
            if not solo:
                task["evidence_view"].update(
                    delivered_peer_references=addressed(w.state["software_events"], audit, actor),
                    rule="Message claims are unverified. Sending version, published patch and tested version can differ. Only cited_checks links an actual sender test.",
                )
            ref = task["validation_scope"]["object_version"]
            task["validation_scope"].update(validation(ref, list(audit["tests"].values()), spec))
            budget = rt.team_budget.snapshot()
            allocation = getattr(rt, "active_delivery_allocation", None)
            closing = budget_view(
                budget, allocation, actor == SIGNER, meta.get("receipt_based_finish_view", False)
            )
            card["decision_context"]["budget"] = closing
            if closing["submission_decision"]:
                card["decision_context"]["next_choice"] = CLOSE
            messages[-1]["content"] = compact(card)
        meta.update(
            shown_wire=identity(shown), context_version="v315", arm="S" if solo else "shared_team"
        )
        return shown, meta

    class Execution(stack.Execution):
        __init__ = clone_function(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(
        **{**vars(stack), "Execution": Execution, "install": install, "view": view}
    )
