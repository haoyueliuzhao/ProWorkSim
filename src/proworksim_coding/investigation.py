"""Only D1 changes the investigation contract. No inference or access to hidden scores."""

import os
import re

DIRECTIVE = """First compare actual investigation paths and returns with the owner's current decision. Look for an unresolved difference between an entry/cause, a boundary/alternative, or a consumer/regression contract. Do not fill a quota. Use A alone if one local fix suffices. ADD_MEMBER only if the observation could change a live decision, no active path covers it, and enough time remains to return it. Reuse a free investigator when possible.
Each question asks for one unknown. job selects an evidence path. distinction names the concrete contrast to observe without predicting its answer or instructing a fix. Prefer a counterexample or trace to an extra patch. Host supplies revision and stop condition. Independent agreement is useful. On return compare the result to the outstanding need before another assignment. A shared observation alone does not imply use."""


def bind(contract, args):
    contrast = " ".join(args["distinction"].split())
    if (
        not contrast
        or contrast.casefold() == contract["question"].casefold()
        or re.search(r"```|^(run|implement|replace|edit|execute|apply)\s", contrast, re.I)
    ):
        raise ValueError(
            "Name the observable contrast separately from the question. No commands or answer."
        )
    contract["expected_evidence"] = contrast + " — " + contract["expected_evidence"]
    contract["done_condition"] = (
        "Return the first discriminating observation with basis, actual version and limits, or report no difference / blocked. Stop duplicate work. No patch required."
    )


def feed(t, m):
    # Latest new public action of each peer since this actor's last turn.
    rows = {}
    for e in reversed(t.events):
        peer = e["actor"]
        tag = e["event_type"]
        if peer == m and tag == "action":
            break
        if (
            peer == m
            or peer not in t.package
            or tag
            not in (
                "artifact_checkpoint",
                "assignment_result",
                "send",
                "test_run",
                "review_import",
                "independent_inspection",
            )
        ):
            continue
        if peer not in rows:
            rows[peer] = dict(
                member=peer,
                event=e["event_id"],
                kind=tag,
                state=e["status"],
                version=e["project_version"],
                files=(e.get("paths") or [])[:3],
                work=e["work_package"],
            )
    return list(rows.values())


def late_window(t, pending, remaining, turn):
    """One last review after new material evidence, preserving two whole owner turns."""
    if not t.task.get("core387") or remaining < 3 * turn:
        return {}
    if any(e["event_type"] == "decision_window" and e.get("reserved_review") for e in t.events):
        return {}
    return {
        k: v
        for k, v in pending.items()
        if v["kind"] in ("candidate", "check", "blocker") and v["member"] == "A"
    }


def archive(t, folder):
    """Pin immutable quiescent state prior to the next owner/OSA operation."""
    for e in reversed(t.events):
        if e["event_type"] == "action":
            break
        if e["event_type"] == "send" and e["actor"] != "A" and e.get("target") == "A":
            kind = "report"
        elif (
            e["event_type"] == "test_run"
            and e["actor"] == "A"
            and e["status"] in ("COLLECTION_ERROR", "FAILED", "ENV_ERROR")
        ):
            kind = "failure"
        elif e["event_type"] == "candidate_health" and e["status"] == "regression":
            kind = "regression"
        else:
            continue
        # Checkpoint writes via atomic replace, so a hard link remains immutable.
        path = folder / ("before-" + kind + ".json")
        if not path.exists():
            os.link(folder / "boundary.json", path)
