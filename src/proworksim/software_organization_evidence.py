"""Organization evidence at a real action boundary. No scoring labels or inferred adoption."""

from collections import defaultdict
import json

from .software_organization_experience import identity
from .software_public_actions import public_action

EDIT = {"write_file", "replace_file", "create_file", "rename_file", "delete_file"}


def project_action(outcome, step):
    e = public_action(outcome, step)
    result = (outcome.get("response") or {}).get("result") or {}
    args = (outcome.get("decision") or {}).get("arguments") or {}
    if result.get("source_reference"):
        e["source_reference"] = result["source_reference"]
    if result.get("message_sequence"):
        e["message_event"] = result["message_sequence"]
        e["message_digest"] = identity(args.get("body", ""))
    if result.get("finding_response"):
        e["finding_response"] = result["finding_response"]
    adoption = (result.get("finding_response") or {}).get("adoption")
    if adoption:
        e["adoption_receipt"] = adoption
    if result.get("versioned_test"):
        v = result["versioned_test"]
        e["versioned_check"] = {
            k: v.get(k)
            for k in (
                "worker_id",
                "source_reference",
                "tree_hash",
                "test_sequence",
                "execution_status",
                "work_packages",
            )
        }
    e["origin"] = {
        "step": step,
        "tool_call_id": (outcome.get("decision") or {}).get("model_tool_call_id"),
        "receipt_sha256": identity(outcome.get("response")),
    }
    return e


def before_decision(events, state):
    graph = state["organization_graph"]
    members = {}
    for actor in graph["members"]:
        own = [e for e in events if e["actor"] == actor and e["status"] == "ok"]
        offered = (state.get("execution_access") or {}).get(actor, {})
        members[actor] = dict(
            owned=[
                t
                for t, w in graph["work"].items()
                if w.get("owner") == actor and not w.get("completed")
            ],
            writes=[
                dict(id=e["id"], path=e.get("path"), version=e.get("version"))
                for e in own
                if e["tool"] in EDIT
            ],
            checks=[e["id"] for e in own if e.get("versioned_check")],
            actions=[e["id"] for e in own],
            accessible={
                k: offered[k]
                for k in ("workspace_tree", "writable_packages", "can_test_in_own_workspace")
                if k in offered
            },
        )
    return dict(
        through_step=events[-1]["step"] if events else 0,
        organization=identity(graph),
        members=members,
        newness_basis="Original actions and evidenced presentation only. Private beliefs are unobserved.",
    )


def typed_candidate(pattern, events, *, scope, alternative, falsifier):
    if (
        not events
        or not scope
        or not alternative
        or not falsifier
        or any(not e.get("origin") for e in events)
    ):
        raise ValueError(
            "An anomaly candidate needs cited original actions and a competing explanation"
        )
    if [e["step"] for e in events] != sorted({e["step"] for e in events}):
        raise ValueError("Repeated or out-of-order anomaly anchors")
    return dict(
        id=identity([pattern, scope, [(e["id"], e["origin"]) for e in events]]),
        pattern=pattern,
        scope=scope,
        observed=[e["id"] for e in events],
        through=events[-1]["step"],
        sources=[e["origin"] for e in events],
        competing=alternative,
        falsifier=falsifier,
        status="candidate",
        organization_need="unknown",
        activated=False,
    )


def _visible_message(node, seq, body):
    if isinstance(node, dict):
        # Match the delivered message itself or its exact projection; numbers alone can be unrelated.
        no = node.get("sequence", node.get("message_sequence"))
        if no == seq and (node.get("body") == body or node.get("message") == body):
            return True
        return any(_visible_message(v, seq, body) for v in node.values())
    if isinstance(node, list):
        return any(_visible_message(v, seq, body) for v in node)
    if isinstance(node, str):
        if node == body and body:
            return True
        if node.startswith(("{", "[")):
            try:
                return _visible_message(json.loads(node), seq, body)
            except (ValueError, RecursionError):
                return False
    return False


def message_chains(outcomes, requests):
    """Never count a sender's copy, suggested next action or unbound green test as adoption."""
    events = [project_action(o, i) for i, o in enumerate(outcomes, 1)]
    by_actor = defaultdict(list)
    for request in requests:
        by_actor[request["member_id"]].append(request)
    chains = []
    for i, e in enumerate(events):
        if "message_event" not in e or not e.get("recipient"):
            continue
        args = outcomes[i]["decision"]["arguments"]
        seq = e["message_event"]
        recipient = e["recipient"]
        body = args.get("body", "")
        if not body:
            continue
        later = events[i + 1 :]
        receipts = [x for x in later if x["actor"] == recipient and x["status"] == "ok"]
        visible = [
            r["request_id"]
            for r in by_actor[recipient]
            if r["step"] > e["step"]
            and any(
                m.get("role") in ("tool", "user") and _visible_message(m.get("content"), seq, body)
                for m in r["wire"]["messages"]
            )
        ]
        replies = [
            x["id"] for x in receipts if x.get("message_event") and x.get("recipient") == e["actor"]
        ]
        checked = [
            x
            for x in receipts
            if (x.get("finding_response") or {}).get("sequence") == seq
            and x["finding_response"].get("status") == "checked"
        ]
        applied = [
            x
            for x in receipts
            if (x.get("adoption_receipt") or {}).get("finding_sequence") == seq
            and (x.get("adoption_receipt") or {}).get("action_sequence")
        ]
        verified = []
        for x in checked:
            proof = x["finding_response"]
            for y in receipts:
                t = y.get("versioned_check") or {}
                if (
                    t.get("test_sequence")
                    and t["test_sequence"] == proof.get("test_sequence")
                    and t["execution_status"] == "PASSED"
                    and t["source_reference"] == proof.get("source")
                    and bool(proof.get("node"))
                    and proof.get("observed") == "passed"
                    and y["step"] <= x["step"]
                ):
                    verified.append(
                        dict(
                            check=y["id"],
                            response=x["id"],
                            target=t["source_reference"],
                            tree=t["tree_hash"],
                        )
                    )
        chains.append(
            dict(
                sequence=seq,
                producer=e["actor"],
                recipient=recipient,
                delivered=e["origin"],
                body_hash=e["message_digest"],
                exact_paid_presentations=visible,
                replies_to_sender=replies,
                explicit_adoptions=[x["id"] for x in applied],
                verified_findings=verified,
                prior_receiver_edits=[
                    x["id"]
                    for x in events[:i]
                    if x["actor"] == recipient and x["tool"] in EDIT and x["status"] == "ok"
                ],
                next_receiver_edit=next((x["id"] for x in receipts if x["tool"] in EDIT), None),
                causal_value=None,
            )
        )
    return chains
