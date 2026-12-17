"""Public tests, uninterrupted follow-through and evidence use in paired continuations."""

from copy import deepcopy
import json
from types import SimpleNamespace
from . import software_team_v327 as prev

FIELDS = {
    "pytest": ("targets", "keyword", "markers"),
    "sympy": ("targets", "keywords"),
    "django": ("targets",),
    "full_only": (),
}
FORMAT = {
    "pytest": "targets: existing relative paths or pytest nodes. keyword and markers are optional strings.",
    "sympy": "targets: existing relative test paths without ::. keywords: array of simple name substrings, not keyword or markers.",
    "django": "targets: dotted test labels within tests/, without tests. prefix, slashes, .py or ::. Inspect the public module first.",
    "full_only": "Only run_tests({}) is supported.",
}
RULE = """Continue your current assignment until you have a useful result, a concrete obstacle or a reason to stop. No mandatory wait. A baseline check cannot certify a later patch. If assigned verification, inspect its source and test a public behavior that could distinguish a bad repair. Pass the version, what was checked and remaining uncertainty to the recipient. Before signing consider contrary evidence. If useful, work_note with key peer_use, peer_challenge or peer_skip and text citing message #N or patch-N records your assessment privately. Use send_message to share it. No extra step is required for delivery."""


def selectable(w, actor):
    # Reuse the executor's actual eligibility boundary. Never invent test IDs or
    # transfer another actor's receipt, even when the two file trees match.
    current = w.org_current_identity(actor)["source_reference"]
    result = []
    for ev in reversed(w.state["software_events"]):
        if ev["kind"] != "test" or ev["actor_id"] != actor or ev.get("executed") is not True:
            continue
        paths = w._test_paths(actor, ev)
        if not paths:
            continue
        result.append(
            dict(
                test_sequence=ev["sequence"],
                current=ev["source_reference"] == current,
                version=ev["source_reference"]["version_id"],
                paths=paths[:4],
                path_count=len(paths),
            )
        )
    return result


def present(shown, receipts):
    messages = shown["messages"]
    body = json.loads(messages[-1]["content"])
    ctx = body["decision_context"]
    frontend = ctx["public_tests"]["frontend"]
    ctx["public_tests"]["form"] = FORMAT[frontend]
    ctx["public_tests"].pop("format_example_only", None)
    ctx["public_tests"]["note"] = (
        "Use an object for selection, not a JSON string. Use {} for full suite only when needed. Empty collection is inconclusive."
    )
    ctx["verification_review"]["registration"] = dict(
        own=receipts[:4],
        total=len(receipts),
        rule=(
            "Optional. Use the exact test_sequence and corresponding check_path. A recorded check states your claim only. Preserve the source version."
            if receipts
            else "No eligible own test. Use send_message to cite a peer result with its source, or run your own check."
        ),
    )
    messages[0]["content"] += "\n" + RULE
    messages[-1]["content"] = prev.compact(body)
    tools = []
    for t in deepcopy(shown["tools"]):
        f = t["function"]
        if f["name"] == "run_tests":
            f["description"] = (
                "Optional public checks on your current version. "
                + FORMAT[frontend]
                + " Use {} for the full suite. evidence_id selects previously adopted immutable evidence."
            )
            selection = f["parameters"]["properties"]["selection"]
            allowed = {"kind", *FIELDS[frontend]}
            selection["properties"] = {
                k: v for k, v in selection["properties"].items() if k in allowed
            }
            selection["properties"]["kind"]["enum"] = ["full"] + (
                [frontend] if FIELDS[frontend] else []
            )
        elif f["name"] == "record_public_check":
            if not receipts:
                continue
            f["description"] = (
                "Optional behavior claim about one of your own executed tests. Choose the matching test_sequence and check_path shown under verification_review.registration. Peer results do not belong to you."
            )
            f["parameters"]["properties"]["test_sequence"]["enum"] = [
                r["test_sequence"] for r in receipts
            ]
        tools.append(t)
    shown["tools"] = tools
    return body


def workflow(strategy, spec, limit, *, arm="B"):
    stack = prev.workflow(strategy, spec, arm, limit)

    def view(raw, actor, role, version, history, w, rt):
        shown, meta = stack.view(raw, actor, role, version, history, w, rt)
        if role == "worker":
            body = present(shown, selectable(w, actor))
            messages = shown["messages"]
            meta.update(
                **prev.prev.evidence.stamps(messages, body["organization_context"], role),
                shown_wire=prev.identity(shown),
                context_version="v328",
            )
            for item in meta.get("snapshots", []):
                idx = item["index"]
                meta["items"][idx]["shown_hash"] = prev.identity(messages[idx])
        return shown, meta

    class Execution(stack.Execution):
        __init__ = prev.prior.clone(
            stack.Execution.__init__, {**stack.Execution.__init__.__globals__, "worker_view": view}
        )

    return SimpleNamespace(**{**vars(stack), "view": view, "Execution": Execution})


def follow_through(step, outcome, origin, actor_version):
    """Audit-only timeline. A note remains a claim and a read never implies adoption."""
    decision = outcome.get("decision") or {}
    name = decision.get("action")
    args = decision.get("arguments") or {}
    if not isinstance(args, dict):
        args = {}
    resp = outcome.get("response") or {}
    data = resp.get("result") or {}
    test = data.get("versioned_test") or {}
    source = test.get("source_reference") or {}
    actor = outcome.get("worker_id")
    test_ref = (
        (source.get("object_id", "") + "/" + source.get("version_id", "")) if source else None
    )
    ok = resp.get("ok") is True
    note = args.get("key") if ok and name == "work_note" else None
    record = dict(
        step=step,
        worker=actor,
        action=name,
        status=outcome.get("status"),
        ok=ok,
        relevant_worker=actor == origin["producer"],
        source=actor_version,
        decision_source_test=bool(
            test_ref
            and actor == origin["producer"]
            and test_ref == origin.get("reviewer_source")
            and name in ("run_tests", "run_patch_review_tests")
            and ok
        ),
        check=(data.get("public_diagnostic") or {}).get("state"),
        cases=(data.get("counts") or {}).get("tests_run"),
        message=data.get("message_sequence") if name == "send_message" and ok else None,
        recipient=args.get("recipient") if name == "send_message" and ok else None,
        patch=(args.get("patch_id") or data.get("patch_id")) if ok else None,
        accepted_merge=bool(
            ok
            and name == "integrate_patch"
            and not data.get("channel_request")
            and not data.get("conflict_count")
        ),
        self_report=note if note in ("peer_use", "peer_skip", "peer_challenge") else None,
    )
    return record


def ongoing_private_lookup(last, candidate, outcome):
    """A shared file lookup alone does not displace an unfinished assignment."""
    if not last or not candidate or not candidate.get("awaiting_delivery_feedback"):
        return False
    prior = candidate.get("previous_assessment") or {}
    if prior.get("status") != "CHANGE" or not prior.get("completed"):
        return False
    if candidate.get("public_signal") or not (outcome.get("response") or {}).get("ok"):
        return False
    if (outcome.get("decision") or {}).get("action") not in {
        "read_file",
        "search_repository",
        "search_file",
        "list_files",
        "diff_workspace",
    }:
        return False
    a, b = last["workload"], candidate["workload"]
    if b["pending"] or b["blocked"] or any(a[k] != b[k] for k in ("findings", "receipts")):
        return False
    gaps = set(candidate["possible_gaps"])
    return bool(gaps) and gaps <= {"overlapping investigation", "unresolved peer evidence"}


class Fit(prev.Fit):
    """For subsequent dynamic trials. The paired study freezes after its one decision."""

    def update(self, graph, step, outcome, observation, event, pending, open_findings):
        last = getattr(self, "last_sent", None)
        current = super().update(graph, step, outcome, observation, event, pending, open_findings)
        if (
            not observation
            and not event
            and not pending
            and not getattr(self, "closing", False)
            and ongoing_private_lookup(last, current, outcome)
        ):
            self.last_sent = last
            return None
        return current
