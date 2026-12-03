"""Deliver project decisions and addressed work evidence on an actual member request."""

from copy import deepcopy

from .software_context_builder_v230 import compact, identity, object_text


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


def present(world, actor, shown, meta):
    world.presenting_material.pop(actor, None)
    if not meta["snapshots"]:
        return
    incoming, advice = pending(world, actor)
    index = meta["snapshots"][-1]["index"]
    msg = shown["messages"][index]
    packet = object_text(msg["content"])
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
