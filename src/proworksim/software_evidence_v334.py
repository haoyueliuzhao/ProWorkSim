"""Public evidence and exact-version accounting. No access to official scoring data."""

from copy import deepcopy
import re

from . import software_candidate_history as history
from . import software_repair_order as orders
from .software_coding_policy import test_fact


def binding(w, row):
    """Classify actual test material on the tested tree, independently of user claims."""
    actor = row["worker_id"]
    tree = w._bundle(actor, reference=row["source_reference"])[2]
    initial = w._bundle(actor, baseline=True)[2]
    selected = set(row.get("selected_files") or ())
    selected.update(x.split("::")[0] for x in (row.get("selection") or {}).get("targets", []))
    changed = {
        p
        for p in tree["files"].keys() | initial["files"].keys()
        if history.differs(tree, initial, p)
    }
    tests = {p for p in changed if history.test_asset(p) or p in selected}
    altered = tests & initial["files"].keys()
    added = tests - altered
    return dict(
        original_tests_changed=len(altered),
        added_tests=len(added),
        test_material="modified" if altered else "added" if added else "original",
        product_changed=bool(changed - tests),
        verification="unconfirmed"
        if test_fact(row)["behavior"] == "unconfirmed"
        else "selected_cases_only",
        requirement_coverage="not_established",
    )


def fact(row):
    return dict(
        sequence=row["test_sequence"],
        source=row["source_reference"],
        tester=row["worker_id"],
        execution=test_fact(row),
        origin=row.get("evidence_binding", {}),
        result=row["execution_status"],
    )


def publication(w, pid):
    p = w._patch(pid)
    ref = p["source_reference"]
    author = p["author"]
    latest = history.share_state(w, author)
    tests = [t for t in w.audit_state()["tests"].values() if t["source_reference"] == ref]
    failures = [
        t["test_sequence"]
        for t in tests
        if t["execution_status"] == "FAILED" and t.get("executed_case_count")
    ]
    newer = [
        k
        for k, x in w._software()["patches"].items()
        if x["author"] == author
        and x["source_reference"]["version_id"] == latest["version"]
        and x["source_reference"] != ref
        and set(x["changed_paths"]) & set(p["changed_paths"])
    ]
    state = "published"
    if latest["version"] != ref["version_id"]:
        state = (
            "reverted_to_base"
            if latest["kind"] == "unchanged"
            else "new_publication"
            if newer
            else "author_moved"
        )
    return dict(
        patch=pid,
        author=author,
        source=ref,
        state=state,
        alternative=newer[-1:] if newer else [],
        failed_here=failures[-3:],
        latest_test_here=fact(tests[-1]) if tests else None,
    )


def retired(card):
    return card["state"] in ("reverted_to_base", "new_publication") and bool(card["failed_here"])


def matches(w, order, test):
    """Only a revision by the failed source's editor may close that repair order."""
    binding = test.get("evidence_binding") or {}
    if (
        not binding.get("product_changed")
        or binding.get("original_tests_changed")
        or binding.get("verification") != "selected_cases_only"
        or test.get("patch_id")
    ):
        return []
    matches = orders.matches(w, order, test)
    tests = w.audit_state()["tests"]
    approved = []
    for seq in matches:
        old = tests[str(seq)]
        if (
            old["source_reference"]["object_id"] == test["source_reference"]["object_id"]
            and old["source_reference"] != test["source_reference"]
            and old.get("files_sha256") != test.get("files_sha256")
            and old.get("files_sha256")
            and test.get("files_sha256")
            and test["worker_id"] == order["editor"]
        ):
            approved.append(seq)
    return approved


def can_repair(w, op, repair_status):
    """D7 schedules an existing editor. It never conveys the other author's private draft."""
    if op.get("role") != "repair_candidate":
        return True
    m = op["member"]
    if not w._editable_packages(m) or history.share_state(w, m)["version"] != op.get("version"):
        return False
    faults = repair_status["failures"] + repair_status["review_failures"]
    if faults:
        return any(f["member"] == m and f["version"] == op["version"] for f in faults)
    return bool(repair_status["test_only"] and history.share_state(w, m)["kind"] == "test_only")


def authorized(w, ops, rs):
    return all(can_repair(w, o, rs) for o in ops if o["operation"] == "TURN")


def classify(w, findings):
    """Receipt support is not proof of semantic accuracy. Do not infer adoption from delivery."""
    tests = w.audit_state()["tests"]
    dispositions = w.audit_state().get("dispositions334", {})
    rows = []
    for f in findings:
        item = deepcopy(f)
        refs = [tests[str(s)] for s in f.get("tests", []) if str(s) in tests]
        own = [
            t
            for t in refs
            if t["worker_id"] == f["producer"]
            and t["source_reference"] == f.get("source_version")
            and t.get("evidence_binding", {}).get("verification") == "selected_cases_only"
        ]
        item.update(
            status="member_claim",
            support=[t["test_sequence"] for t in own],
            independence_basis="pre_exchange_observation"
            if f.get("first_observation_before_exchange")
            else "unknown",
            adoption=dispositions.get(str(f["sequence"]), "unresolved"),
            independent_truth="not_inferred",
        )
        rows.append(item)
    return rows


def record_disposition(w, actor, arguments, result):
    """Only an actual recipient replying to the original author can attest to a disposition."""
    body = arguments.get("body", "")
    ref = re.search(r"(?im)^Responds-To:\s*(\d+)\s+(accepted|disputed|deferred)\b", body)
    if not ref or not result.get("message_sequence"):
        return
    for f in w.audit_state().get("organization_findings", []):
        if (
            str(f["sequence"]) == ref[1]
            and f["recipient"] == actor
            and arguments.get("recipient") == f["producer"]
        ):
            w.audit_state().setdefault("dispositions334", {})[ref[1]] = dict(
                claimed=ref[2].lower(),
                recipient=actor,
                reply=result["message_sequence"],
                adopted_in_code="unconfirmed",
            )
            return


def exposed(w, actor, ctx):
    tests = list(w.audit_state()["tests"].values())
    current = w.org_current_identity(actor)["source_reference"]
    own = [t for t in tests if t["source_reference"] == current]
    ctx["current_verification"] = dict(
        source=current,
        checks=[fact(t) for t in own[-3:]],
        status="no_current_behavior_check"
        if not any(
            t.get("evidence_binding", {}).get("verification") == "selected_cases_only" for t in own
        )
        else "selected_cases_only",
        note="New or edited tests are not original regression evidence. A pass only covers selected behavior.",
    )
    inbox = [
        f for f in w.audit_state().get("organization_findings", []) if f.get("recipient") == actor
    ]
    ctx["received_claims"] = [
        dict(
            id=f["sequence"],
            sender=f["producer"],
            claim=f["hypothesis"][:200],
            support=f["support"],
            disposition=f["adoption"],
        )
        for f in classify(w, inbox[-3:])
    ]
    cards = [publication(w, x["id"]) for x in ctx["workspace"].get("available", [])]
    ctx["publication_status"] = cards
    return cards
