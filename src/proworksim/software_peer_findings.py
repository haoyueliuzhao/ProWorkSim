"""Track source-bound engineering concerns shared on the project's member-to-member channel."""

import re

from .software_work_scope import FILE

SIGNAL = re.compile(
    r"\b(?:counterexample|regression|unverified|fails?|failed|failing|before the fix|baseline|"
    r"does not|must|should|expected|instead|incorrect|missing|reproduc\w*|assert\w*|boundary|"
    r"discriminating)\b|反例|复现|未验证|预期|遗漏|失败|边界",
    re.I,
)
RESPONSE = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "sequence": {"type": "integer", "minimum": 1},
        "disposition": {"enum": ["checked", "declined"]},
        "reason": {"type": "string", "minLength": 1, "maxLength": 600},
        "test_sequence": {"type": "integer", "minimum": 1},
        "applied_action_sequence": {
            "type": "integer",
            "minimum": 1,
            "description": "Optional. Cite your recorded edit that used this finding, before the named check on the tested version.",
        },
        "node": {"type": "string", "minLength": 1},
    },
    "required": ["sequence", "disposition", "reason"],
    "allOf": [
        {
            "if": {"properties": {"disposition": {"const": "checked"}}},
            "then": {"required": ["test_sequence", "node"]},
        }
    ],
}


def extract(body, explicit=None):
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    paths = list(dict.fromkeys(s for s in FILE.findall(body) if "/" in s))
    relevant = [line for line in lines if SIGNAL.search(line)]
    if not explicit and not (
        relevant
        and (
            paths
            or any(
                word in body.lower()
                for word in ("test", "assert", "receipt", "reproduce", "测试", "用例")
            )
        )
    ):
        return None
    # Keep literal evidence, including a statement in the middle of a long message.
    ranked = sorted(
        relevant, key=lambda line: (not bool(FILE.search(line)), -len(SIGNAL.findall(line)))
    )
    return {
        "claim": explicit or "",
        "excerpts": [line[:320] for line in ranked[:3]],
        "reported_paths": paths[:12],
        "basis": "member report; verify against public evidence",
    }


def record(world, actor, args, result):
    seq = result.get("message_sequence")
    if not seq:
        return
    report = extract(args["body"], args.get("finding"))
    if not report:
        return
    ref = world.org_current_identity(actor)["source_reference"]
    item = dict(
        sequence=seq,
        sender=actor,
        recipient=args["recipient"],
        task=args.get("task_id"),
        sender_version=ref,
        status="open",
        **report,
    )
    world.audit_state().setdefault("peer_findings", {})[str(seq)] = item
    result["public_finding"] = {"sequence": seq, "status": "open"}


def response(world, actor, args):
    """A checked disposition binds an actual subsequent, named receipt on today's candidate."""
    reply = args["finding_response"]
    item = world.audit_state().get("peer_findings", {}).get(str(reply["sequence"]))
    if not item or (item["recipient"], item["sender"]) != (actor, args["recipient"]):
        world.org_reject(
            "Reply to a finding you received, addressed to its sender.", "unknown_peer_finding"
        )
    if not reply["reason"].strip():
        world.org_reject(
            "Give the observed result or the reason to decline.", "finding_reason_required"
        )
    if "applied_action_sequence" in reply and reply["disposition"] != "checked":
        world.org_reject("An applied edit needs a checked finding.", "finding_adoption_check")
    result = {"status": reply["disposition"], "reason": reply["reason"], "actor": actor}
    if reply["disposition"] == "checked":
        from .software_work_test_evidence import node_outcomes

        seq = reply["test_sequence"]
        test = world.audit_state()["tests"].get(str(seq))
        current = world.org_current_identity(actor)["source_reference"]
        owner = actor
        if test and test.get("patch_id") and test["source_reference"] != current:
            owner = world._patch(test["patch_id"])["author"]
            current = world.org_current_identity(owner)["source_reference"]
        if (
            not test
            or seq <= item["sequence"]
            or test["worker_id"] != actor
            or test["source_reference"] != current
            or test["execution_status"] not in {"PASSED", "FAILED"}
        ):
            world.org_reject(
                "Cite your subsequent public test on your current version.", "finding_test_version"
            )
        event = world.state["software_events"][seq - 1]
        files = world._bundle(actor, reference=current)[2]["files"]
        node = reply["node"]
        outcome = node_outcomes(event, files).get(node)
        if outcome not in ("passed", "failed", "error"):
            world.org_reject(
                "Cite a named case actually executed by this receipt.", "finding_test_node"
            )
        result.update(
            test_sequence=seq,
            node=node,
            observed=outcome,
            source=current,
            source_owner=owner,
            relevance="recipient's stated interpretation",
        )
        matched = any(
            c.get("oracle_verified") and node in c.get("matched_nodes", {})
            for c in test["requirement_claims"]
        )
        if outcome != "passed" or not matched:
            result.update(
                status="open",
                check_reported=True,
                relevance="failed or unbound behavior check; finding remains open",
            )
        if "applied_action_sequence" in reply:
            n = reply["applied_action_sequence"]
            if not item["sequence"] < n < seq:
                world.org_reject(
                    "Cite your edit between the delivered finding and this test.",
                    "finding_adoption_order",
                )
            edit = world.state["software_events"][n - 1]
            ref = edit.get("source_reference") or {}
            paths = set(edit.get("paths", []))
            relevant = set(item.get("reported_paths", []))
            if (
                edit.get("actor_id") != actor
                or edit.get("kind") != "edit"
                or not paths
                or ref.get("object_id") != current["object_id"]
                or (relevant and not paths & relevant)
            ):
                world.org_reject(
                    "The cited edit must be yours and concern the reported material.",
                    "finding_adoption_source",
                )
            touched = paths & relevant if relevant else paths
            if ref != current:
                original = world._bundle(actor, reference=ref)[2]
                tested = world._bundle(actor, reference=current)[2]
                if any(
                    (
                        p in original["files"],
                        original["files"].get(p),
                        original.get("entry_metadata", {}).get(p),
                    )
                    != (
                        p in tested["files"],
                        tested["files"].get(p),
                        tested.get("entry_metadata", {}).get(p),
                    )
                    for p in touched
                ):
                    world.org_reject(
                        "The cited edit's content changed before the named check.",
                        "finding_adoption_version",
                    )
            result["adoption"] = dict(
                finding_sequence=item["sequence"],
                action_sequence=n,
                edited_source=ref,
                tested_source=current,
                paths=sorted(touched),
                check_sequence=seq,
                verified=result["status"] == "checked",
                basis="recipient citation plus native edit and named test",
            )
    return item, result


def changed_version(world, actor):
    for item in world.audit_state().get("peer_findings", {}).values():
        resolution = item.get("resolution", {})
        if item["status"] == "checked" and resolution.get("source_owner") == actor:
            current = world.org_current_identity(actor)["source_reference"]
            if current != resolution["source"]:
                item.update(status="open", reopened_on=current)


def view(world, actor=None):
    items = list(world.audit_state().get("peer_findings", {}).values())
    if actor:
        items = [r for r in items if actor in (r["sender"], r["recipient"])]
    pending = [r for r in items if r["status"] == "open"]
    closed = [r for r in items if r["status"] != "open"]
    if not items:
        return {}
    return dict(
        open=pending[-5:],
        earlier_open=[
            dict(
                sequence=r["sequence"],
                owner=r["recipient"],
                task=r["task"],
                reported_paths=r["reported_paths"][:3],
            )
            for r in pending[:-5]
        ],
        recent_dispositions=[{"sequence": r["sequence"], **r["resolution"]} for r in closed[-2:]],
        source="read_work_event(sequence) by the sender or recipient",
    )
