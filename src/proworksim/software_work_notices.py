"""Deliver project decisions and addressed work evidence on an actual member request."""

from copy import deepcopy

from .software_context_builder_v230 import compact, identity, object_text
from . import software_work_test_evidence as checks
from . import software_public_regressions as regressions


def work_access(world, actor):
    closed = [
        tid
        for tid, w in world.dynamic()["work"].items()
        if w["completion"] and not w["children"] and world._task(tid)["owner"] == actor
    ]
    row = {"writable": world._editable_packages(actor), "completed_owned": closed}
    if closed:
        row["to_add_or_change_a_check"] = (
            "Use reopen_work(task_id, reason) on the relevant owned package first. Edit, run the check on the new version, "
            "pin its patch and close the package again before submission."
        )
    return row


def pending(world, actor):
    audit = world.audit_state()
    cursor = audit.get("presented_messages", {}).get(actor, 0)
    incoming = []
    for event in world.state["software_events"][cursor:]:
        if event.get("recipient") != actor or event["kind"] not in {"work_message", "handoff"}:
            continue
        body = event.get("body") or event.get("message")
        if body:
            incoming.append(
                dict(
                    sequence=event["sequence"],
                    sender=event["actor_id"],
                    task=event.get("task_id"),
                    text=body,
                    patch=event.get("patch_id"),
                )
            )
        if len(incoming) == 4:
            break
    advice = []
    # A later strategy assessment supersedes an old KEEP instruction. No automatic worker action.
    for key, entry in reversed(audit["patch_journal"].items()):
        if entry["status"] == "CHANGE":
            break
        note = entry.get("worker_advice")
        if note and note["actor"] == actor:
            if not entry.get("advice_presented"):
                advice.append({"decision": key, **note})
            break
    return incoming, advice


def present(world, actor, shown, meta, raw=None):
    world.presenting_material.pop(actor, None)
    if not meta["snapshots"]:
        return
    incoming, advice = pending(world, actor)
    index = meta["snapshots"][-1]["index"]
    msg = shown["messages"][index]
    packet = object_text(msg["content"])
    if raw:
        source = object_text(raw["messages"][index]["content"]) or {}
        ready = source.get("observation", {}).get("delivery_readiness") or {}
        actions = [r[0] for r in ready.get("review_routes", []) if r]
        if ready.get("explicit_submission_available"):
            actions = ready["next_actions"]
        if actions:
            # A completed current assignment leaves a live SDK session addressable.
            # Expose only the current review handoff's recipient from the native schema.
            recipients = {
                a["arguments"]["to_member"]
                for a in actions
                if a["actor"] == actor and a["tool"] == "handoff_patch"
            }
            if recipients:
                original = next(
                    (t for t in raw["tools"] if t["function"]["name"] == "handoff_patch"), None
                )
                if original:
                    allowed = original["function"]["parameters"]["properties"]["to_member"].get(
                        "enum", ()
                    )
                    eligible = recipients.intersection(allowed)
                    target = next(
                        (t for t in shown["tools"] if t["function"]["name"] == "handoff_patch"),
                        None,
                    )
                    if eligible and target is None:
                        target = deepcopy(original)
                        target["function"]["parameters"]["properties"]["to_member"]["enum"] = []
                        shown["tools"].append(target)
                    if target is not None and eligible:
                        domain = target["function"]["parameters"]["properties"]["to_member"]
                        domain["enum"] = sorted(set(domain.get("enum", ())) | eligible)
            offered = {t["function"]["name"] for t in shown["tools"]}
            relevant = [a for a in actions if a["actor"] == actor and a["tool"] in offered]
            if relevant:
                packet["delivery_action"] = relevant[0]
                packet.pop("delivery_gap", None)
            elif actor in {s["actor"] for r in ready.get("review_routes", []) for s in r}:
                packet["delivery_waiting_for"] = [
                    {k: a[k] for k in ("actor", "tool", "patch_id") if k in a} for a in actions
                ]
    work = world.dynamic()["work"]
    own = {
        t: (r.get("file_scope") or "package scope")
        for t, r in work.items()
        if not r["children"] and not r["completion"] and world._task(t)["owner"] == actor
    }
    packet["current_file_authority"] = dict(
        owned=own,
        action="To delegate or request exact files send organization_request.file_scope to organization_strategy. Check the activated package before promising edits.",
    )
    tasks = world._software()["tasks"]
    related = [
        r
        for r in world.audit_state()["requests"].values()
        if r.get("file_scope")
        and actor in {r["sender"], r["file_scope"]["worker"], tasks.get(r["task"], {}).get("owner")}
    ]
    if related:
        row = related[-1]
        packet["current_file_authority"]["latest_request"] = {
            k: row[k]
            for k in (
                "id",
                "task",
                "file_scope",
                "status",
                "owner_confirmation_required",
                "reason",
                "needed_change",
            )
            if k in row
        }
    if incoming:
        packet["new_addressed_evidence"] = incoming
    if advice:
        packet["organization_next_action"] = advice
    access = work_access(world, actor)
    if access["completed_owned"]:
        packet["verification_workflow"] = access
    pending_findings = [
        r
        for r in world.audit_state().get("peer_findings", {}).values()
        if r["status"] == "open" and r["recipient"] == actor
    ]
    if pending_findings:
        packet["open_peer_findings"] = dict(
            sequences=[r["sequence"] for r in pending_findings],
            last_paths=pending_findings[-1]["reported_paths"][:4],
            follow_up="Use read_work_event for the original. Reply with finding_response after testing or declining.",
        )
    if getattr(world, "repair_verification_goal", None):
        proof = world.repair_verification(actor, world.org_current_identity(actor))
        packet["repair_verification"] = proof
    tests = list(world.audit_state()["tests"].values())
    if tests:
        current = world.org_current_identity(actor)
        final = world.final_validation(actor)
        if final.get("public_failure_summary"):
            packet["final_candidate_test_failures"] = dict(
                source=final["source_reference"],
                **final["public_failure_summary"],
                access="Project summary. Original report pages are readable by the tester.",
            )
            if (
                final.get("outstanding_public_checks")
                and current["source_reference"] == final["source_reference"]
            ):
                packet["next_version_checks"] = final["outstanding_public_checks"]
            if final.get("next_public_check"):
                packet["final_candidate_test_failures"]["next_check"] = final["next_public_check"]
        if (
            current["source_reference"] != final["source_reference"]
            and world._tree_hash(actor, current) != final["tree_hash"]
        ):
            own_summary = regressions.presentation(regressions.pending(world, actor, current))
            if own_summary:
                packet["own_workspace_test_failures"] = own_summary
        comparison = checks.baseline_comparisons(tests, world._tree_hash(actor, current))
        if comparison:
            packet["baseline_test_comparison"] = comparison[-1]
        control = checks.latest_test_file_control(tests, world._tree_hash(actor, current))
        if control:
            packet["changed_test_on_original_code"] = control
    msg["content"] = compact(packet)
    meta["items"][index]["shown_hash"] = identity(msg)
    delivered = dict(
        messages=[r["sequence"] for r in incoming], advice=[r["decision"] for r in advice]
    )
    meta["addressed_material_in_request"] = delivered
    world.presenting_material[actor] = delivered


def acknowledge(world, actor, request):
    material = world.presenting_material.pop(actor, {})
    if not any(material.values()):
        return
    with world.store.lock():
        world.state = world.store.load()
        audit = world.audit_state()
        if material["messages"]:
            seen = audit.setdefault("presented_messages", {})
            seen[actor] = max(seen.get(actor, 0), max(material["messages"]))
        for key in material["advice"]:
            audit["patch_journal"][key]["advice_presented"] = request
        audit.setdefault("request_presentations", {})[request] = {
            "actor": actor,
            **deepcopy(material),
        }
        world.store.save(world.state)


def channel_excerpt(body, limit=800):
    if len(body) <= limit:
        return body
    # Preserve both the author's lead and their conclusion when the full note is long.
    return body[: limit // 2] + "\n[…]\n" + body[-limit // 2 :]
