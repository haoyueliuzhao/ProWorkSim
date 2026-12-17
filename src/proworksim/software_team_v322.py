"""Public release, feedback-aware organization and actual test scope for local pilots."""

from copy import deepcopy
import json
import re
from types import SimpleNamespace

from . import software_team_v321 as legacy
from . import software_fit_reassessment_v310_1 as previous
from .software_assignment_contract import patch_refs
from .software_organization_world_v223_1 import library
from .software_context_builder_v230 import compact, identity
from .software_worker_feedback import target_candidates
from .tool_outcomes import ToolRejection

PROJECT = legacy.PROJECT
Strategy = legacy.Strategy
mid = legacy.mid
RELEASE = (
    "Publish your own changed workspace as a fixed cumulative patch. task_ids=[] publishes an unbound version, "
    "including your prior work after reassignment. Explicit IDs must be currently owned leaf packages. "
    "Publishing neither completes work nor transfers ownership. Share the returned ID. The recipient decides whether to integrate."
)
GUIDANCE = {
    "django": "Use kind django and dotted targets relative to tests/ without .py or a tests. prefix.",
    "pytest": "Use kind pytest and existing repository-relative test files or node IDs.",
    "sympy": "Use kind sympy with existing public test paths and optional keywords.",
    "full_only": "Use run_tests({}) for the full public suite.",
}


def published_tools(tools, enabled):
    tools = deepcopy(tools)
    for row in tools:
        fn = row.get("function", row)
        if fn["name"] == "fix_patch" and enabled:
            fn["description"] = RELEASE
            fn["parameters"]["properties"]["task_ids"]["minItems"] = 0
    return tools


def test_hint(w, actor):
    entry = getattr(w, "public_test_entry", None)
    if not entry or not entry.get("argv"):
        return {}
    kind = library.frontend(entry)
    _, _, tree = w._bundle(actor)
    hint = dict(frontend=kind, form=GUIDANCE[kind], full={})
    if kind == "full_only":
        return hint
    for path in sorted(tree["files"]):
        if not re.search(r"(^|/)test_[a-zA-Z0-9_]+\.py$", path):
            continue
        if kind == "django" and not path.startswith("tests/"):
            continue
        target = path[6:-3].replace("/", ".") if kind == "django" else path
        selection = dict(kind=kind, targets=[target])
        try:
            library.selected_entry(
                entry, selection, files=tree["files"], entry_metadata=tree["entry_metadata"]
            )
        except ValueError:
            continue
        hint["format_example_only"] = dict(selection=selection)
        hint["note"] = "Syntax example only. Select relevant cases from the public tree."
        break
    return hint


def classify(record):
    counts = record.get("counts") or {}
    n = counts.get("tests_run")
    if not record.get("executed"):
        return "not_executed"
    if n is None:
        return "unparsed"
    if counts.get("errors") and not n:
        return "collection_or_setup_error"
    if not n:
        return "zero_cases"
    return "passed" if record.get("passed") is True else "failed"


def compare_counts(text):
    matches = re.findall(r"^Ran (\d+) tests? in ", text, re.M)
    return int(matches[0]) if len(matches) == 1 else None


class World(legacy.World):
    def _tool_definitions(self, project_id):
        return published_tools(
            super()._tool_definitions(project_id), self.allow_unbound_publication
        )

    def _action_fix_patch(self, actor, project_id, task_ids, message):
        current = self.org_current_identity(actor)["source_reference"]
        result = super()._action_fix_patch(actor, project_id, task_ids, message)
        if (
            result["source_reference"] != current
            or self._patch(result["patch_id"])["author"] != actor
        ):
            raise ValueError("Source changed at publication")
        if self.allow_unbound_publication:
            result.update(binding="owned" if task_ids else "unbound", completes_work=False)
        return result

    def _tool_project_action(self, actor, project_id, tool, arguments, interface_profile=None):
        try:
            data = super()._tool_project_action(
                actor, project_id, tool, arguments, interface_profile
            )
        except ToolRejection as e:
            if e.rejection["code"] == "public_test_selection_invalid":
                hint = test_hint(self, actor)
                hint.pop("format_example_only",None)
                # Do not resolve an inaccessible patch or evidence object on a failed action.
                if hint and tool == "run_tests" and not arguments.get("evidence_id"):
                    candidates = target_candidates(self.public_test_entry,self._bundle(actor)[2],
                        arguments.get("selection"),self.candidate_summary(actor)["changed_paths"])
                    hint.update(suggestions=candidates, note="These are eligible public paths only. Inspect the module for relevant cases. Nothing ran.")
                else:
                    hint["note"]="Inspect the addressed source for a valid target. Nothing ran."
                self.org_reject(
                    str(e) + " " + compact(hint),
                    "public_test_selection_invalid",
                    public_entry=hint,
                    executed=False,
                )
            raise
        if tool in {"run_tests", "run_patch_review_tests"}:
            data["case_status"] = classify(data)
            if data["case_status"] == "unparsed":
                report = self._software()["test_reports"].get(data.get("report_id"), {})
                text = (
                    report.get("visible_result", report)
                    .get("groups", {})
                    .get("public_repository_tests", {})
                    .get("output", "")
                )
                data["stdout_count_diagnostic"] = compare_counts(text)
        return data


def card(shown, actor, w):
    msg = shown["messages"][-1]
    payload = json.loads(msg["content"])
    ctx = payload["decision_context"]
    hint = test_hint(w, actor)
    if hint:
        ctx["public_tests"] = hint
    org = payload["organization_context"]
    queue = list(w.control().get("priority", []))
    org["scheduling"] = dict(
        priority_queue=queue,
        head=next(iter(queue), None),
        rule="TURN joins the queue. Signing protection may take precedence.",
    )
    _, _, bundle = w._bundle(actor)
    info = w.candidate_summary(actor)
    paths = info["changed_paths"]
    patches = w._software()["patches"]
    available = [
        dict(
            id=pid,
            author=patches[pid]["author"],
            paths=patches[pid]["changed_paths"][:6],
            source=ref,
        )
        for pid, ref in patch_refs(w, actor).items()
        if patches[pid]["author"] != actor and pid not in bundle["included_patch_ids"]
    ]
    ctx["workspace"] = dict(
        version=info["source_reference"],
        changed_count=len(paths),
        paths=paths[:10],
        included=bundle["included_patch_ids"],
        available=available[-6:],
        available_count=len(available),
        state="changed" if paths else "unchanged",
        path_types=sorted(
            {"test" if re.search(r"(^|/)(tests?/|test_|testing/)", p) else "other" for p in paths}
        ),
        recent_checks=[
            dict(t, same_source=t["source_reference"] == info["source_reference"])
            for t in info["public_checks"][-3:]
        ],
    )
    if w.allow_unbound_publication:
        ctx["publish"] = dict(
            owned_leaves=[
                t
                for t, v in w.dynamic()["work"].items()
                if not v["children"] and w._task(t)["owner"] == actor
            ],
            unbound="fix_patch with task_ids=[] publishes only your own current changes; it does not complete any package.",
        )
    if actor == legacy.base.SIGNER and not paths:
        ctx["next_choice"] = (
            "Your candidate is EMPTY. Submission now ends the task without a repair. Inspect available patches and decide whether to integrate or make a justified repair. You may still finish explicitly."
        )
    msg["content"] = compact(payload)
    shown["tools"] = published_tools(shown["tools"], w.allow_unbound_publication)


def workflow(strategy, spec, arm, limit, *, release=True, feedback=True):
    stack = legacy.workflow(strategy, spec, arm, limit)

    def install(prepared, owner):
        w = stack.install(prepared, owner)
        w.__class__ = World
        w.allow_unbound_publication = release
        w.feedback_control = feedback

        class Profile(type(owner.membership_profile)):
            def wire_tools(self):
                return published_tools(super().wire_tools(), release)

        owner.membership_profile = Profile(True)
        return w

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        if role == "worker":
            card(shown, actor, w)
            for item in meta.get("snapshots", []):
                i = item["index"]
                meta["items"][i]["shown_hash"] = identity(shown["messages"][i])
            meta.update(shown_wire=identity(shown), context_version="v322")
        return shown, meta

    class Execution(stack.Execution):
        __init__ = legacy.base.clone_function(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(
        **{**vars(stack), "install": install, "view": view, "Execution": Execution}
    )


# Match a still-open issue to its last evaluated public evidence, ignoring
# changes in ownership, version and queues induced by the controller itself.
def stale_trigger(last, proposed, *, observation, event, action, error=None, risk=False):
    if not last or not proposed or observation or event or risk or proposed.get("public_signal"):
        return False
    if error or action in (
        "complete_work",
        "complete_evidence",
        "integrate_patch",
        "fix_patch",
        "handoff_patch",
        "staff_done",
        "staff_wait",
    ):
        return False
    prior = proposed.get("previous_assessment") or {}
    if prior.get("status") != "CHANGE":
        return False
    old, new = last["workload"], proposed["workload"]
    if prior.get("version") != new["version"]:
        return False
    if any(old[k] != new[k] for k in ("findings", "blocked", "pending", "receipts")):
        return False
    if set(old["owners"]) != set(new["owners"]):
        return False
    # A new overlap or newly stranded owner matters even while an older
    # finding is outstanding. Never treat an owner transfer as a new receipt.
    return set(proposed["possible_gaps"]).issubset(last["possible_gaps"])


class Fit(previous.Fit):
    def budget(self, remaining, request_bound):
        below = remaining < 2 * request_bound
        self.new_resource_risk = below and not getattr(self, "closing", False)
        self.closing = below

    def update(self, graph, step, outcome, observation, event, pending, open_findings):
        last = getattr(self, "last_sent", None)
        action = (outcome.get("decision") or {}).get("action")
        error = (
            ((outcome.get("response") or {}).get("error") or {}).get("rejection", {}).get("code")
        )
        risk = getattr(self, "new_resource_risk", False)
        if risk or error in {
            "dynamic_owner_required",
            "work_setup_incomplete",
            "dynamic_identity",
            "dynamic_collaboration_required",
            "structural_merge_conflict",
        }:
            event = event or dict(type="execution_feedback", reason=[error or "resource_risk"])
        candidate = super().update(graph, step, outcome, observation, event, pending, open_findings)
        if stale_trigger(
            last,
            candidate,
            observation=observation,
            event=event,
            action=action,
            error=error,
            risk=risk,
        ):
            self.last_sent = last
            return None
        return candidate
