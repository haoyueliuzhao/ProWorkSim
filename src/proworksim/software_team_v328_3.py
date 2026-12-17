"""Version-aware review and voluntary completion for the current local team."""

from collections import Counter
from types import SimpleNamespace
import json

from . import software_team_v328_1 as old
from . import software_assignment_policy as policy
from . import software_live_fit_v310 as live
from .software_context_builder_v230 import compact, identity
from .software_team_v315 import BOUND
from .tool_outcomes import ToolRejection

SIGNER = old.SIGNER
PROJECT = old.base.prev.PROJECT
Fit = old.Fit
project_state = old.project_state
public_progress = old.base.public_progress
finalize_decision = old.finalize_decision
follow_through = old.previous.follow_through
GUIDE = """Use command outcomes, version comparisons and requirement support separately.
A passing file or another person's check does not prove a user behavior. Cite the original
tester and version. Mark your own implementation checks as self-checks. Revisit a changed
target only if accessible. Send findings or explain an access gap to the recipient.
Once your work is shared, yield unless there is a concrete unresolved contribution."""
REVIEW = """Inspect verification follow-up before deciding. An implementer's check is a self-check.
Prefer a reachable current version, an independent reviewer and a distinct unmet behavior.
Do not infer coverage from a passing file. KEEP if current responsibilities are sufficient."""


def baseline(t, journal):
    """Use the actual isolated comparison only for this exact unchanged test selection."""
    link = t.get("baseline_comparison") or {}
    if not (
        link.get("status") == "compared"
        and link.get("source") == "isolated_original_tree"
        and link.get("candidate_tree") == t.get("tree_hash")
        and t.get("tree_hash")
        and link.get("baseline_tree")
        and link["baseline_tree"] != t["tree_hash"]
        and link.get("selection") == t.get("selection")
        and t.get("selection")
        and t.get("test_command")
        and link.get("changed_test_files") == []
        and link.get("baseline_stdout")
        and link.get("comparison_id")
    ):
        return None
    counts = (t.get("observed") or {}).get("counts") or {}
    n = (counts.get("failed") or 0) + (counts.get("errors") or 0)
    named = {k: v for k, v in journal.get("failed", {}).items() if not k.startswith("@")}
    if not n or n != len(named) or len(named) != len(journal["failed"]):
        return None
    kinds = Counter(v.get("classification") for v in named.values())
    if any(v.get("sequence") != t["test_sequence"] for v in named.values()):
        return None
    if kinds != (t.get("public_failure_summary") or {}).get("counts"):
        return None
    return dict(
        source="isolated_original_tree",
        also_on_baseline=kinds["also_on_baseline"],
        pass_to_failure=kinds["regression"],
        other=n - kinds["also_on_baseline"] - kinds["regression"],
    )


def evidence(tests, journals, actor, current):
    """Preserve contrary evidence until a real recheck covers every affected case."""
    ordered = sorted(tests, key=lambda t: t["test_sequence"])
    content = old.source_id(current)
    pending = {}
    comparisons = {}
    inherited = []
    visited = False
    for idx, t in enumerate(ordered):
        if t["worker_id"] != actor:
            continue
        seq = t["test_sequence"]
        journal = journals.get(str(seq), {})
        outcome = t["execution_status"]
        counts = (t.get("observed") or {}).get("counts") or {}
        failures = (counts.get("failed") or 0) + (counts.get("errors") or 0)
        nodes = old.journal_nodes(journal)
        failed = {k for k, v in nodes.items() if v == "failed"}
        if not t.get("executed_case_count") and not failed and not failures:
            continue
        same = bool(content and content == old.source_id(t))
        exact = same and current["source_reference"] == t["source_reference"]
        visited |= exact and source_check(t)
        contrast = old.comparison(t, ordered[:idx], journals)
        isolated = baseline(t, journal)
        if not contrast or (isolated and not contrast["pass_to_failure"]):
            contrast = isolated or contrast
        if contrast:
            comparisons[seq] = contrast
        selection = identity([t.get("test_command"), t.get("selection")])
        if same and outcome == "PASSED" and not failures and not failed and t.get("test_command"):
            for k, (_, prior) in list(pending.items()):
                if k[0] == selection and prior and all(nodes.get(n) == "passed" for n in prior):
                    del pending[k]
        if outcome != "FAILED" or not (failed or failures):
            continue
        if contrast and contrast.get("also_on_baseline") == failures and failures:
            inherited.append(
                dict(
                    sequence=seq,
                    affected_cases=failures,
                    version=t["source_reference"]["version_id"],
                )
            )
            continue
        relation = (
            "CURRENT_FAILED"
            if exact
            else "SAME_CONTENT_FAILED"
            if same
            else "EARLIER_FAILURE_RECHECK"
        )
        # An incomplete rerun must not displace earlier failures of the same command.
        known = frozenset(failed) if len(failed) >= failures else frozenset()
        k = (selection, old.source_id(t) or seq, known or seq)
        pending[k] = (
            dict(
                sequence=seq,
                actor=actor,
                version=t["source_reference"]["version_id"],
                relation=relation,
                failures=max(failures, len(failed)),
                selection=t.get("selection"),
                contrast=contrast,
            ),
            known,
        )
    risks = sorted(
        (x for x, _ in pending.values()),
        key=lambda x: (x["relation"] != "EARLIER_FAILURE_RECHECK", x["sequence"]),
        reverse=True,
    )
    return dict(
        current_tested=visited,
        risks=risks[:3],
        total_risks=len(risks),
        contrasts=comparisons,
        reproduced_on_original=inherited[-2:],
    )


def world_evidence(w, actor):
    audit = w.audit_state()
    return evidence(
        audit["tests"].values(),
        audit.get("public_case_journals", {}),
        actor,
        w.org_current_identity(actor),
    )


def source_check(t):
    """A test command is not a verification claim."""
    count = t.get("executed_case_count")
    return bool(count and count > 0 and t.get("execution_status") in ("PASSED", "FAILED"))


def followups(state, targets, tests):
    """Re-evaluate existing assignments without modifying the graph or granting access."""
    result = []
    graph = state["organization_graph"]
    access = state["execution_access"]
    for task, prior in targets.items():
        work = graph["work"].get(task)
        if not work or work.get("completed") or work.get("children"):
            continue
        who, owner = work.get("reviewer"), work["owner"]
        if not who or who != prior["reviewer"] or owner != prior["recipient"]:
            continue
        target = state["project_graph"]["structural_facts"]["owner_versions"].get(task)
        if not target:
            continue
        version = policy.source_key(target)
        row = dict(
            task=task,
            reviewer=who,
            recipient=owner,
            target=version,
            original=prior["target"],
            needs=list(work.get("requirement_refs") or work.get("scope") or []),
        )
        result.append(row)
        if not all(m in access and graph["members"].get(m) == "live" for m in (owner, who)):
            row.update(status="member_unavailable")
            continue
        op = dict(task=task, member=who)
        route = live.access_route(state, op)
        if route not in {"same_tree", "granted_patch"}:
            row.update(status="needs_access", route=route)
            continue
        if route == "granted_patch" and "run_patch_review_tests" not in access[who].get(
            "native_tools", ()
        ):
            row.update(status="needs_access", route="no_review_tool")
            continue
        binding = live.binding(state, op)
        if route == "granted_patch":
            if binding["patch"] in access[who].get("opened_reviews", ()):
                row["entry"] = "run_patch_review_tests"
            elif "open_patch_review" in access[who].get("native_tools", ()):
                row["entry"] = "open_patch_review"
            else:
                row.update(status="needs_access", route="no_open_tool")
                continue
        else:
            row["entry"] = "run_tests"
        row.update(binding)
        reviewed = version if route == "granted_patch" else binding["own_source"]
        row["renewed"] = any(
            binding.get(k) != prior.get(k) for k in ("target", "own_source", "patch", "route")
        )
        row["purpose"] = (
            "baseline reproduction only" if version.endswith("/v1") else "check current candidate"
        )
        checks = [
            t
            for t in tests
            if t["worker_id"] == who
            and source_check(t)
            and policy.source_key(t["source_reference"]) == reviewed
            and t.get("tree_hash")
            and t["tree_hash"] == access[owner]["workspace_tree"]
            and (route != "granted_patch" or t.get("patch_id") == binding["patch"])
        ]
        # Authorship must travel through integration, even if the workspace ID changed.
        authored = (
            who == owner
            or who in work.get("authors", [])
            or (
                route == "same_tree"
                and not version.endswith("/v1")
                and any(
                    access[who].get("published_versions", {}).get(pid) == reviewed
                    for pid in access[who].get("own_patches", [])
                )
            )
        )
        row.update(
            status="self_check_only" if authored else "tested_scope_only" if checks else "assigned",
            checks=[t["test_sequence"] for t in checks][-3:],
        )
    return result


def current_reviews(w, rt, strategy):
    if not strategy.organize or not strategy.targets:
        return []
    graph = policy.snapshot(w)
    active = set(w.organization_active_members()) - set(rt.stopped) - set(rt.work_ended)
    versions = {}
    members = set()
    for task in strategy.targets:
        work = graph["work"].get(task)
        if not work or work.get("completed") or work.get("children"):
            continue
        own = work["owner"]
        if own in active:
            versions[task] = w.org_current_identity(own)["source_reference"]
            members.update([own, work.get("reviewer")])
    state = dict(
        organization_graph=graph,
        project_graph={"structural_facts": {"owner_versions": versions}},
        execution_access={m: policy.capability(w, rt, m) for m in members & active},
    )
    return followups(state, strategy.targets, w.audit_state()["tests"].values())


class Strategy(old.base.Strategy):
    def assess(self, state, ask):
        actor = state["project_graph"].get("candidate_validation", {}).get("target_member")
        review = world_evidence(self.world, actor) if actor in state["execution_access"] else None
        frame = old.responsibilities(state, review)
        frame["verification_follow_up"] = followups(
            state, self.targets, self.world.audit_state()["tests"].values()
        )

        def send(wire, phase):
            shown = old.advise(wire, frame)
            if "responsibility_review" in json.loads(shown["messages"][-1]["content"]):
                shown["messages"][0]["content"] += "\n" + REVIEW
            return ask(shown, phase)

        return super().assess(state, send)


def empty_guard(budget, confirmed):
    return (
        not confirmed
        and budget["available_tokens"] > 2 * BOUND
        and min(budget["remaining_attempts"], budget["remaining_decisions"]) > 1
    )


class Runtime(old.base.peer.Runtime):
    def should_offer_finish_review(self, actor):
        if actor == SIGNER:
            return True
        w = self.prepared.world
        handoff = self.progress().get(actor, {})
        if handoff.get("state") == "unpublished" or w._conflicts(actor):
            return True
        if any(
            x["reviewer"] == actor and x["status"] == "assigned"
            for x in current_reviews(w, self, w.review_strategy)
        ):
            return True
        if actor in w.control().get("priority", ()):
            return True
        return any(
            d.get("status") == "pending" and actor == d.get("owner")
            for d in (w.protocol().get("graph_control") or {}).get("duties", {}).values()
        )

    def _step(self):
        out = super()._step()
        actor = out.get("worker_id")
        if actor == SIGNER:
            err = ((out.get("response") or {}).get("error") or {}).get("rejection") or {}
            if err.get("code") == "empty_candidate_confirmation":
                self.roles[actor]["confirm_empty"] = err["context"]["source_reference"]
            else:
                self.roles[actor].pop("confirm_empty", None)
        return out


class World(old.World):
    def _action_delivery_readiness(self, actor, project_id):
        view = super()._action_delivery_readiness(actor, project_id)
        if (
            actor == SIGNER
            and not self.protocol()["terminal"]
            and not self.candidate_summary(actor)["changed_paths"]
        ):
            view.update(
                ready_to_submit=False,
                state="EMPTY_CANDIDATE",
                gaps=[dict(kind="no_change")],
                next_actions=[dict(actor=actor, tool="diff_workspace")],
            )
        return view

    def _action_fix_patch(self, actor, project_id, task_ids, message):
        try:
            return super()._action_fix_patch(actor, project_id, task_ids, message)
        except ValueError as exc:
            if str(exc) != "No changed entry to publish":
                raise
            self.org_reject(
                "No changes in your current tree. No patch was published. Inspect the original source or share a finding instead.",
                "empty_publication",
            )

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        if (
            actor == SIGNER
            and project_id == PROJECT
            and tool == "submit_integration"
            and not arguments
            and not self.protocol()["terminal"]
            and actor in self.available_workers()
        ):
            rt = self.handoff_runtime
            summary = self.candidate_summary(actor)
            ref = summary["source_reference"]
            if not summary["changed_paths"] and empty_guard(
                rt.team_budget.snapshot(), rt.roles[actor].get("confirm_empty") == ref
            ):
                self.org_reject(
                    "Empty candidate. No submission saved. Inspect available work or repair the issue. Only repeat submit_integration({}) on your next turn to explicitly finish without a repair.",
                    "empty_candidate_confirmation",
                    source_reference=ref,
                )
        try:
            return super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        except ToolRejection as exc:
            if tool == "complete_work" and exc.rejection["code"] == "dynamic_completion_version":
                self.org_reject(
                    "This patch does not bind the current package and version. To close your own code package omit patch_id for automatic pinning. Published changes remain available without closure.",
                    "dynamic_completion_version",
                )
            raise


def present(body, review, tasks, confirmed=False):
    ctx = body["decision_context"]
    val = body["task_context"]["validation_scope"]
    org = body["organization_context"]
    actor = org["member"]
    ws = ctx["workspace"]
    diagnostics = ctx["verification_review"]
    common = {
        seq
        for seq, c in review["contrasts"].items()
        if c.get("also_on_baseline") and not c.get("other") and not c.get("pass_to_failure")
    }
    flagged = {r["sequence"] for r in review["risks"]}
    diagnostics["current_failures"] = [
        r for r in diagnostics["current_failures"] if r["cases"] and r["sequence"] not in common
    ]
    if not flagged:
        diagnostics.pop("priority", None)
    for row in val["exact_version_checks"]:
        match = review["contrasts"].get(row["sequence"])
        if match:
            row["comparison"] = match
            if match.get("source") == "isolated_original_tree":
                row["contrast"] = [
                    k for k in ("also_on_baseline", "pass_to_failure", "other") if match[k]
                ]
        elif not row.get("cases"):
            row["contrast"] = ["no_confirmed_cases"]
    for row in ctx["workspace"].get("recent_checks", []):
        if row["worker_id"] == actor and row["test_sequence"] in review["contrasts"]:
            row["baseline_contrast"] = review["contrasts"][row["test_sequence"]]
    val["unmatched_failures"] = [s for s in val.get("unmatched_failures", []) if s not in common]
    for row in [*val["behavior_status"].values(), *val.get("latest_evidence", [])]:
        for field in ("status", "state"):
            if row.get(field) == "CANDIDATE_CHECKED":
                row[field] = "TEST_RAN_BEHAVIOR_UNVERIFIED"
    val["interpretation"] = (
        "A command can pass without exercising a requirement. A file link alone is an unverified claim. A failure reproduced on the original does not establish a new regression."
    )
    ctx["regression_review"] = {
        **{k: v for k, v in review.items() if k != "contrasts"},
        "rule": "Original failures remain recorded. Only current-version tests are direct evidence. A previous failure is a reason to recheck, not a verdict.",
    }
    # A live, exact grant or matching workspace is needed to show a replacement route.
    own = [x for x in tasks if x["reviewer"] == actor]
    if own:
        org["verification_targets"] = own
    else:
        org.pop("verification_targets", None)
    pending = [x for x in tasks if x["recipient"] == actor or actor == SIGNER]
    if pending:
        ctx["verification_follow_up"] = pending
    for a in org["assignments"]:
        job = a["member_assignment"]
        if "verify" in job["duties"]:
            job["check_scope"] = a["package"]["related_requirements"]
            if "receive" in job["duties"] and a["package"]["owner"] != actor:
                job["verification_recipient"] = a["package"]["owner"]
    if own:
        ctx["verification_advice"] = (
            "Distinguish baseline reproduction from candidate checks. Self-checks are not independent. With no current route, request a published version or report the gap. Do not reuse an old receipt."
        )
    if actor == SIGNER and not ws["changed_count"]:
        ctx["current_delivery"]["state"] = "EMPTY_CANDIDATE"
        ctx["next_choice"] = (
            "No repair yet. Repeat submit_integration({}) now only to give up explicitly."
            if confirmed
            else "No repair yet. A baseline pass cannot fix the issue. Inspect available patches or continue the repair. A first empty submission asks for confirmation when there is time."
        )
    elif actor == SIGNER and any(
        x["status"] in ("self_check_only", "needs_access", "member_unavailable") for x in pending
    ):
        ctx["next_choice"] += (
            " Check the verification gap and decide whether to obtain distinct evidence before signing."
        )
    if "optional_closure" in ctx:
        ctx["optional_closure"]["rule"] = (
            "Close only your own work. For code omit patch_id to pin automatically. An unbound patch can be shared but cannot close a package. For evidence use an actual passing test_sequence from own_passing_checks. Closure is optional."
        )
    return body


def evidence_tools(shown, body, receipts):
    """Constrain only the optional evidence closure. A teammate's ID can never be used."""
    member = body["organization_context"]["member"]
    ctx = body["decision_context"]
    current = ctx["workspace"]["version"]
    checks = sorted(
        {
            r["test_sequence"]
            for r in receipts
            if r["source_reference"] == current
            and r["worker_id"] == member
            and r["execution_status"] == "PASSED"
            and source_check(r)
        }
    )
    if "optional_closure" in ctx:
        ctx["optional_closure"]["own_passing_checks"] = checks
    tools = []
    for tool in shown["tools"]:
        fn = tool["function"]
        if fn["name"] == "complete_evidence":
            if not checks:
                continue
            field = fn["parameters"]["properties"]["test_sequence"]
            field["enum"] = [i for i in checks if i in field.get("enum", checks)]
            if not field["enum"]:
                continue
            fn["description"] = (
                "Optional. Use your latest passing same-version test for this package. A message or a peer's test cannot close evidence. Other revision and permission checks still apply."
            )
        tools.append(tool)
    shown["tools"] = tools


def worker_view(shown, review, tasks, confirmed=False, receipts=()):
    body = old.worker_view(shown, review)
    present(body, review, tasks, confirmed)
    evidence_tools(shown, body, receipts)
    msgs = shown["messages"]
    msgs[0]["content"] = (
        msgs[0]["content"].replace(
            "CANDIDATE_CHECKED may mean a worker-linked file only, without a verified assertion.",
            "TEST_RAN_BEHAVIOR_UNVERIFIED denotes a check without a verified assertion.",
        )
        + "\n"
        + GUIDE
    )
    msgs[-1]["content"] = compact(body)
    for t in shown["tools"]:
        fn = t["function"]
        if fn["name"] == "submit_integration":
            fn["description"] = (
                "Signer only. Submit your current tree now. Open packages and tests are advisory. Resolve conflicts first. Empty submissions fail and require a repeat on the next signer turn when budget permits."
            )
        if fn["name"] == "complete_work":
            fn["description"] = (
                "Optional for your own code. Omit patch_id for automatic pinning. An unbound publication cannot close work. Publishing and signing do not require closure."
            )
    return body


def workflow(strategy, spec, limit):
    stack = old.previous.workflow(strategy, spec, limit)

    def install(prepared, owner):
        w = stack.install(prepared, owner)
        w.__class__ = World
        strategy.world = w
        w.review_strategy = strategy

        class Profile(type(owner.membership_profile)):
            runtime_type = Runtime

        owner.membership_profile = Profile(True)
        return w

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        if role == "worker":
            confirmed = rt.roles[actor].get("confirm_empty")
            tasks = current_reviews(w, rt, strategy)
            body = worker_view(
                shown,
                world_evidence(w, actor),
                tasks,
                bool(confirmed and confirmed == w.org_current_identity(actor)["source_reference"]),
                w.audit_state()["tests"].values(),
            )
            msgs = shown["messages"]
            meta.update(
                **old.base.prev.evidence.stamps(msgs, body["organization_context"], role),
                shown_wire=identity(shown),
                context_version="v328.3",
            )
            for item in meta.get("snapshots", []):
                i = item["index"]
                meta["items"][i]["shown_hash"] = identity(msgs[i])
        return shown, meta

    class Execution(stack.Execution):
        __init__ = old.base.prior.clone(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(
        **{**vars(stack), "install": install, "view": view, "Execution": Execution}
    )
