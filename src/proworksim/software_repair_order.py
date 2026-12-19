"""Track an OSA repair assignment without inventing work packages or changing write grants."""

from copy import deepcopy

from . import software_candidate_history as versions
from . import software_repair_cycle as repair

EDITS = {"write_file", "replace_file", "create_file", "delete_file", "rename_file"}
EXPECTED = "Revised product and repeat check on that version, or a documented blocker. A reproduction alone is not a product repair."


def assign(w, rt, op):
    m = op["member"]
    status = repair.repair_state(
        w, set(w.available_workers()) - set(rt.stopped) - set(rt.work_ended)
    )
    tests = w.audit_state()["tests"]
    sources = []
    for risk in status["failures"] + status["review_failures"]:
        test = tests.get(str(risk["test"]))
        if not test:
            continue
        sources.append(
            dict(
                sequence=risk["test"],
                tester=test["worker_id"],
                owner=risk["member"],
                version=risk["version"],
                patch=risk.get("patch"),
                new_regression=risk.get("new_regression", False),
            )
        )
    # An action is assigned to one editor. Do not make it answer for every
    # unrelated failure in the team. Prefer evidence on that editor's draft.
    focus = next((m0 for m0 in (m, repair.SIGNER) if any(x["owner"] == m0 for x in sources)), None)
    if sources:
        focus = focus or sources[-1]["owner"]
        sources = [x for x in sources if x["owner"] == focus]
    return dict(
        id=op["signal"],
        editor=m,
        start_version=op["version"],
        packages=status["editors"].get(m, []),
        expected=EXPECTED,
        test_only=status["test_only"],
        evidence=sources,
        stage="assigned",
        attempts=0,
        correction="unused",
        product_version=None,
        checks=[],
    )


def public(order):
    return {k: deepcopy(v) for k, v in order.items() if k != "private_hint"}


def display(w, order):
    data = public(order)
    if order.get("private_hint"):
        data["recovery"] = order["private_hint"]
    tests = w.audit_state()["tests"]
    for source in data["evidence"]:
        if source["tester"] == order["editor"]:
            source["own_selection"] = tests.get(str(source["sequence"]), {}).get("selection")
    return data


def matches(w, order, test):
    """Same failing nodes, selector and test material, never just a coincidental green suite."""
    if not test.get("test_basis") or not test.get("test_command"):
        return []
    audit = w.audit_state()
    journal = audit.get("public_case_journals", {})
    passed = set(journal.get(str(test["test_sequence"]), {}).get("passed", []))
    matched = []
    for source in order["evidence"]:
        seq = str(source["sequence"])
        old = audit["tests"].get(seq, {})
        failed = set(journal.get(seq, {}).get("failed", {}))
        if (
            failed
            and not any(k.startswith("@") for k in failed)
            and failed <= passed
            and all(old.get(k) == test.get(k) for k in ("test_command", "selection", "test_basis"))
            and old.get("execution_status") == "FAILED"
            and old.get("executed_case_count")
            and test["test_sequence"] > source["sequence"]
        ):
            matched.append(source["sequence"])
    return matched


def advance(order, w, result):
    """Reserve at most one correction per assignment; never replay an action."""
    order["attempts"] += 1
    if order["correction"] == "pending":
        order["correction"] = "consumed"
        order.pop("private_hint", None)
    reply = result.get("response") or {}
    decision = result.get("decision") or {}
    tool = decision.get("action")
    args = decision.get("arguments") or {}
    v = reply.get("result") or {}
    order["last_action"] = tool or result.get("status")
    fmt = result.get("status") == "model_format_feedback" or tool == "model_format_feedback"
    if reply.get("ok") is False or fmt:
        rejection = (reply.get("error") or {}).get("rejection") or {}
        order["last_rejection"] = rejection.get("code") or ("format" if fmt else "unknown")
        if order["correction"] == "unused" and order["stage"] != "original_failures_rechecked":
            order["correction"] = "pending"
            order["private_hint"] = dict(
                code=order["last_rejection"],
                tool=tool,
                advice="Correct the rejected arguments or choose a different valid tool. Do not repeat the failed request.",
            )
            context = rejection.get("context") or {}
            for key in ("existing_paths", "recovery", "public_entry"):
                if key in context:
                    order["private_hint"][key] = deepcopy(context[key])
        return
    if not reply.get("ok"):
        return
    if (
        tool in EDITS
        or tool in {"integrate_patch", "recover_candidate", "resolve_conflict"}
        and v.get("source_reference")
    ):
        changed = [args.get("path"), args.get("new_path")] if tool in EDITS else v.get("paths", [])
        product = any(p and not versions.test_asset(p) for p in changed)
        order["last_version"] = v["source_reference"]["version_id"]
        order.pop("publication", None)
        if product or order["product_version"]:
            order["product_version"] = v["source_reference"]["version_id"]
            order["stage"] = "edited_awaiting_check"
        else:
            order["stage"] = "test_material_changed"
        order["checks"] = []
    elif tool == "run_tests" and v.get("executed"):
        test = v.get("versioned_test") or {}
        if not order["product_version"] or not test.get("executed_case_count"):
            return
        ref = w.org_current_identity(order["editor"])["source_reference"]
        if (
            test.get("source_reference") != ref
            or test.get("worker_id") != order["editor"]
            or ref["version_id"] != order["product_version"]
        ):
            return
        if test["execution_status"] == "FAILED":
            order["stage"] = "failed_again"
            order["checks"] = []
        elif test["execution_status"] == "PASSED":
            order["checks"] = sorted(set(order["checks"] + matches(w, order, test)))
            if order["checks"] and set(order["checks"]) == {
                f["sequence"] for f in order["evidence"]
            }:
                order["stage"] = "original_failures_rechecked"
            elif order["stage"] != "failed_again":
                order["stage"] = "passed_other_or_partial_check"
        order["last_test"] = test["test_sequence"]
    elif tool == "fix_patch":
        order["publication"] = dict(
            patch=v.get("patch_id"), version=v["source_reference"]["version_id"]
        )
    elif tool == "request_organization":
        order["blocker_reported"] = True
