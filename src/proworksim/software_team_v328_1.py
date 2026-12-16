"""Source-bound regression review for workers and organization-only reassessment."""

from copy import deepcopy
import json
from types import SimpleNamespace

from . import software_team_v328 as previous
from .software_context_builder_v230 import compact, identity
from .tool_outcomes import ToolRejection

base = previous.prev
Fit = previous.Fit
project_state = base.project_state
finalize_decision = base.finalize_decision
SIGNER = base.SIGNER
REVIEW = """Compare the current responsibilities with the missing outcome before changing them.
A shared lookup alone is weak evidence. An existing verifier or a duplicate patch may already cover the work.
Distinguish missing evidence from an observed regression. If contrary evidence exists, check who can correct
the candidate, who has access to recheck the new version, and who will receive the result. Repeating an old
baseline check cannot resolve a candidate regression. Prefer KEEP when current duties already cover these
needs. If changing, choose a listed plan with a distinct feasible product. Choose only organization, never
implementation details or a technical action. Preserve the specified response fields."""
GUIDE = """A reviewer may inspect and test accessible versions directly. Only an owner begins implementation.
For peer results cite the author and version. Distinguish a behavior you exercised from a test title.
When a public check regresses, reconsider your last change and any alternative from a teammate. Prefer
rechecking the affected cases on the actual candidate before signing. A new version number alone does not
resolve a failure. Keep the choice of repair, validation and submission with the responsible worker."""


def diagnosis(t):
    d = deepcopy(t.get("diagnostic") or {})
    counts = (t.get("observed") or {}).get("counts") or d.get("counts") or {}
    outcome = t["execution_status"]
    d.update(execution=outcome, counts=counts)
    if outcome == "FAILED" and d.get("state") in (None, "UNKNOWN", "PASSED"):
        d.update(
            state="FAILED", cause="unclassified" if not d.get("exception") else "exception reported"
        )
    return d


def source_id(t):
    fields = (t.get("files_sha256"), t.get("entry_metadata_sha256"))
    return fields if all(fields) else None


def journal_nodes(journal):
    def named(k):
        return not k.startswith("@")

    return {
        **{k: "passed" for k in journal.get("passed", []) if named(k)},
        **{k: "failed" for k in journal.get("failed", {}) if named(k)},
    }


def comparison(t, earlier, journals):
    """Only compare the same public test selection on an identified, unmodified test set."""
    link = t.get("baseline_comparison") or {}
    if not (
        link.get("status") == "compared"
        and link.get("candidate_tree") == t.get("tree_hash")
        and link.get("baseline_tree")
        and t.get("tree_hash")
        and t.get("tree_hash") != link["baseline_tree"]
        and link.get("selection") == t.get("selection")
        and t.get("test_command")
        and link.get("changed_test_files") == []
    ):
        return None
    for b in reversed(earlier):
        if not (
            b["test_sequence"] < t["test_sequence"]
            and b.get("on_baseline_content")
            and b.get("tree_hash") == link["baseline_tree"]
            and b.get("selection") == t["selection"]
            and b.get("test_command") == t["test_command"]
        ):
            continue
        seq = link.get("baseline_test_sequence")
        stdout = link.get("baseline_stdout")
        if (
            not (seq or stdout)
            or (seq and seq != b["test_sequence"])
            or (stdout and stdout != (b.get("observed") or {}).get("stdout_sha256"))
        ):
            continue
        before, after = [journal_nodes(journals.get(str(x["test_sequence"]), {})) for x in (b, t)]
        if not before or before.keys() != after.keys():
            continue
        if any(
            len(before) != x.get("executed_case_count") or not x.get("named_outcomes_digest")
            for x in (b, t)
        ):
            continue
        return dict(
            baseline_worker=b["worker_id"],
            baseline_sequence=b["test_sequence"],
            candidate_worker=t["worker_id"],
            candidate_sequence=t["test_sequence"],
            cases=len(before),
            baseline_passed=sum(v == "passed" for v in before.values()),
            candidate_passed=sum(v == "passed" for v in after.values()),
            pass_to_failure=sum(before[k] == "passed" and after[k] == "failed" for k in before),
            failure_to_pass=sum(before[k] == "failed" and after[k] == "passed" for k in before),
        )
    return None


def evidence(tests, journals, actor, current):
    """Keep failures by content and selection, without awarding fresh same-version test credit."""
    ordered = sorted(tests, key=lambda x: x["test_sequence"])
    key = source_id(current)
    ref = current["source_reference"]
    traces = []
    open_cases = {}
    contrasts = {}
    visited = False
    for i, t in enumerate(ordered):
        if t["worker_id"] != actor:
            continue
        seq = t["test_sequence"]
        c = comparison(t, ordered[:i], journals)
        if c:
            contrasts[seq] = c
        match = bool(key and key == source_id(t))
        same = ref == t["source_reference"] and match
        cases = journal_nodes(journals.get(str(seq), {}))
        if same and t.get("executed_case_count"):
            visited = True
        selection = identity([t.get("test_command"), t.get("selection")])
        if t["execution_status"] == "PASSED" and match and cases:
            # A narrower check, a different tree or skipped items do not retire the warning.
            for k, (old, nodes) in list(open_cases.items()):
                if k[0] == selection and nodes and all(cases.get(n) == "passed" for n in nodes):
                    del open_cases[k]
        if t["execution_status"] == "FAILED" and t.get("executed_case_count"):
            failed = {n for n, v in cases.items() if v == "failed"}
            count = (t.get("observed", {}).get("counts") or {}).get("failed") or 0
            if not failed and not count:
                continue
            status = (
                "CURRENT_FAILED"
                if same
                else "SAME_CONTENT_FAILED"
                if match
                else "EARLIER_FAILURE_RECHECK"
            )
            entry = dict(
                sequence=seq,
                actor=actor,
                version=t["source_reference"]["version_id"],
                relation=status,
                failures=max(count, len(failed)),
                selection=t.get("selection"),
                contrast=c,
            )
            open_cases[selection, source_id(t) or seq] = (
                entry,
                failed if len(failed) >= count else set(),
            )
    traces = [x for x, _ in open_cases.values()]
    traces.sort(
        key=lambda x: (x["relation"] != "EARLIER_FAILURE_RECHECK", x["sequence"]), reverse=True
    )
    return dict(
        current_tested=visited, risks=traces[:3], total_risks=len(traces), contrasts=contrasts
    )


def escape_hint(text, old):
    if not old or old in text or "\\n" not in old:
        return None
    decoded = old.replace("\\n", "\n")
    if text.count(decoded) != 1:
        return None
    return dict(line=1 + text.count("\n", 0, text.index(decoded)), automatic_replacement=False)


def edit_message(hint):
    return (
        "The old text contains literal backslash-n. Replacing only those with actual line breaks "
        f"matches once starting at line {hint['line']}. No edit was made. Check whether literal "
        "backslashes are intended. Re-read there and retry with exact text and correct JSON escaping."
    )


class World(base.World):
    def test_receipt(self, event, patch_id=None, report=None):
        row = super().test_receipt(event, patch_id, report)
        row["diagnostic"] = diagnosis(row)
        return row

    def _action_replace_file(self, actor, project_id, path, old, new):
        try:
            return super()._action_replace_file(actor, project_id, path, old, new)
        except ToolRejection as exc:
            err = exc.rejection
            if (
                err["code"] != "replacement_not_unique"
                or err["context"].get("exact_occurrences") != 0
            ):
                raise
            text = self._text_entry(self._bundle(actor, write=True)[2], path)
            hint = escape_hint(text, old)
            if not hint:
                raise
            raise ToolRejection(
                edit_message(hint),
                code=err["code"],
                category=err["category"],
                context={**err["context"], "newline_hint": hint},
            ) from exc


def world_evidence(w, actor):
    audit = w.audit_state()
    return evidence(
        audit["tests"].values(),
        audit.get("public_case_journals", {}),
        actor,
        w.org_current_identity(actor),
    )


def worker_view(shown, review):
    messages = shown["messages"]
    body = json.loads(messages[-1]["content"])
    ctx = body["decision_context"]
    org = body["organization_context"]
    val = body["task_context"]["validation_scope"]
    diagnostics = ctx["verification_review"]
    for row in diagnostics["diagnostics"]:
        if (
            row.get("state") == "UNKNOWN"
            and (row.get("counts") or {}).get("failed")
            and row.get("returncode") not in (None, 0)
        ):
            row.update(
                state="FAILED",
                execution="FAILED",
                cause="exception reported" if row.get("exception") else "unclassified",
            )
    for row in val["exact_version_checks"]:
        matched = review["contrasts"].get(row["sequence"])
        if matched:
            row.update(comparison=matched, contrast=["matched_public_nodes"])
    ctx["regression_review"] = dict(
        **{k: v for k, v in review.items() if k != "contrasts"},
        rule="CURRENT_FAILED is an exact receipt. SAME_CONTENT_FAILED is a previous failure on identical files and metadata. EARLIER_FAILURE_RECHECK is a risk on a different version, not proof of current failure. Only same-version evidence counts for completion.",
    )
    for assignment in org["assignments"]:
        who = assignment["member_assignment"]
        if "verify" in who["duties"] and assignment["package"]["owner"] != org["member"]:
            who["verification_access"] = (
                "Review directly. Do not begin_work for another owner's package. Confirm target version and access before testing. Report any gap to its owner."
            )
    if review["risks"]:
        ctx["verification_review"]["priority"] = (
            "Review regression_review before signing. A prior green baseline does not prove a new candidate correct."
        )
    messages[0]["content"] += "\n" + GUIDE
    messages[-1]["content"] = compact(body)
    return body


def responsibilities(state, review=None):
    work = state["organization_graph"]["work"]
    p = state["project_graph"]
    return dict(
        duties=[
            dict(
                task=k,
                owner=r.get("owner"),
                reviewer=r.get("reviewer"),
                active_roles=[
                    dict(member=m, role=role)
                    for task, m, role in state["organization_graph"].get("roles", {}).values()
                    if task == k
                ],
            )
            for k, r in work.items()
            if not r.get("children") and not r.get("completed")
        ],
        observations=(p.get("trigger") or {}).get("possible_gaps", []),
        risks=(review or {}).get("risks", []),
        decision="Identify the unresolved product, its current owner, the intended checker and recipient. Compare their actual access and available version. Choose an adjustment only for a distinct missing responsibility.",
    )


def advise(wire, frame):
    out = deepcopy(wire)
    body = json.loads(out["messages"][-1]["content"])
    if (body.get("repair") or {}).get("mode") != "confirm":
        out["messages"][0]["content"] += "\n" + REVIEW
        body["responsibility_review"] = frame
        out["messages"][-1]["content"] = compact(body)
    return out


class Strategy(base.Strategy):
    def assess(self, state, ask):
        actor = state["project_graph"].get("candidate_validation", {}).get("target_member")
        review = world_evidence(self.world, actor) if actor in state["execution_access"] else None
        frame = responsibilities(state, review)
        return super().assess(state, lambda wire, phase: ask(advise(wire, frame), phase))


def workflow(strategy, spec, limit):
    stack = previous.workflow(strategy, spec, limit)

    def install(prepared, owner):
        w = stack.install(prepared, owner)
        w.__class__ = World
        strategy.world = w
        return w

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        if role == "worker":
            body = worker_view(shown, world_evidence(w, actor))
            msgs = shown["messages"]
            meta.update(
                **base.prev.evidence.stamps(msgs, body["organization_context"], role),
                shown_wire=identity(shown),
                context_version="v328.1",
            )
            for item in meta.get("snapshots", []):
                i = item["index"]
                meta["items"][i]["shown_hash"] = identity(msgs[i])
        return shown, meta

    class Execution(stack.Execution):
        __init__ = base.prior.clone(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(
        **{**vars(stack), "install": install, "view": view, "Execution": Execution}
    )
