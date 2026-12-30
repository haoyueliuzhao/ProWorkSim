"""v352-R. Pure functions shared by the host and the isolated SDK worker."""

import json

FINISH_OWNER = (
    "finish requests export of your current checkout. Pending feedback may reopen a turn. "
    "Only a confirmed export completes delivery. Budget exhaustion is not delivery."
)
FINISH_PEER = (
    "finish requests closure of your work. The final owner exports their own checkout. "
    "Pending messages may reopen your turn."
)
DISPOSITIONS = ("checked", "adopted", "rejected")


def surface(routing):
    peers = routing["direct"]
    replies = {
        key: author
        for key, author in routing["reply_authors"].items()
        if author in peers and key in routing["reply_ids"]
    }
    return dict(
        share=bool(peers),
        recipients=peers,
        replies=replies,
        apply_artifact=list(routing.get("available_artifacts", [])),
        finish=True,
    )


def share_error(cap, recipient, reply, disposition):
    if not cap["share"] or recipient not in cap["recipients"]:
        return "No delivery. Select an active contact."
    if reply and cap["replies"].get(reply) != recipient:
        return (
            "No delivery. Use an available finding from the chosen recipient or send a new message."
        )
    if disposition and (not reply or disposition not in DISPOSITIONS):
        return "No delivery. A disposition requires a reply to an available finding."
    return None


def instruction(cap, phase, priority=None):
    guidance = priority or (
        "Work from public evidence first. Peer material is queued."
        if phase == "independent"
        else "Compare the current candidate with relevant evidence. Check the exact version."
    )
    if cap["share"]:
        guidance += " Use share for a new finding or blocker."
        if cap["replies"]:
            guidance += (
                " Only for a reply to the original author, use reply_to and optionally disposition."
            )
    if cap["apply_artifact"]:
        guidance += " Inspect the supplied files before choosing apply_artifact. Verify changes after adoption."
    return guidance


def bind_surface(routing, functions, materials):
    """Single final rendering pass, after visibility of delivered files is known."""
    header, _, payload, guide = routing["context"].split("\n", 3)
    state = json.loads(payload)
    cap = surface(routing)
    available = {x["function"]["name"]: x["function"] for x in functions}
    cap["finish"] = "finish" in available
    if "share" not in available:
        cap.update(share=False, recipients=[], replies={})
    if "apply_artifact" not in available:
        cap["apply_artifact"] = []
    phase = state["coordination"]["phase"]
    owner = state["you"] == state["integrator"]
    msg = FINISH_OWNER if owner else FINISH_PEER
    state["capabilities"] = cap
    state["next_action"] = instruction(cap, phase)
    ctx = state["coordination"]
    if cap["share"]:
        ctx["reporting"] = (
            "Use the assigned consumer. Prioritize any required report recipients. State evidence and limits."
        )
    else:
        ctx.pop("reporting", None)
        guide = guide.replace("Use share for findings and limits.", "")
    if materials is not None:
        if not cap["apply_artifact"]:
            materials.pop("patch_note", None)
        if "public_test" not in available:
            materials.pop("verification_guide", None)
        elif not cap["share"] and "verification_guide" in materials:
            materials["verification_guide"] = materials["verification_guide"].replace(
                "Share the first counterexample or blocker promptly.",
                "Record any counterexample or blocker.",
            )
    common = (
        "Use your private persistent checkout. No network. Tree IDs refer to content. "
        "Use current assignments over history. Tool results and peer reports may be incomplete. "
        "A delivered file is not integrated until applied. A probe does not certify the candidate. "
    )
    if routing.get("aligned"):
        if owner:
            msg = "A valid finish seals and submits your current checkout. Inspect the final tree and check its behavior and regressions first. No automatic submission."
        if phase == "solo":
            common = "Use your persistent checkout. No network. You own the entire issue. Test results only cover the selected cases. "
    if cap["finish"]:
        common += msg
        available["finish"]["description"] = msg + " Supply message and optional summary."
    if cap["share"]:
        common += " Published snapshots go to their consumers. Use share with attach_patch for standalone probes."
        params = available["share"]["parameters"]
        params["additionalProperties"] = False
        props = params["properties"]
        props["recipient"]["enum"] = cap["recipients"]
        props["message"]["minLength"] = 1
        if cap["replies"]:
            props["reply_to"]["enum"] = list(cap["replies"])
            props["disposition"]["enum"] = list(DISPOSITIONS)
        else:
            props.pop("reply_to", None)
            props.pop("disposition", None)
    original_guide = guide
    phase = ctx.get("delivery_phase")
    if owner and phase in ("last_opportunity", "owner_review"):
        guide = (
            "Your next request might not fit. If the checkout is ready call finish now with an honest summary. "
            "No automatic submission. Do not claim tests you did not run."
            if phase == "last_opportunity"
            else "Only you are scheduled now. Review the actual checkout and outstanding issues, then submit with finish before the budget expires."
        )
        # Closing changes the priority, not the reply or attachment capabilities.
        # Keep next_action from instruction() alongside the owner-only reminder.
    if routing.get("final_choice"):
        if not owner or set(available) != {"finish"}:
            raise ValueError("invalid delivery window")
        common = (
            "This is your last decision. Only an explicit finish submits your current checkout."
        )
        guide = (
            "Decide now. If the current checkout is your best viable fix, call finish with message "
            "summarizing changes, actual tests and remaining risks. Unavailable checks are not failures. "
            "If an old test conflicts with the issue, explain the discrepancy. Do not assert success. "
            "To decline submission, give a plain text reason without calling a tool."
        )
        state["next_action"] = "Submit via finish or decline. No further tools or turns."
    if (
        owner
        and routing.get("team_review")
        and not state.get("owner_progress", {}).get("changed", True)
    ):
        if routing.get("final_choice"):
            guide = "There is no candidate change. An empty submission cannot solve this task. Decline with an honest plain-text explanation."
        else:
            state["next_action"] += " " + state.get(
                "next_priority",
                "Check the issue and implement a repair. A passing baseline is not a candidate.",
            )
    if routing.get("persistent_role") and (
        routing.get("final_choice") or phase in ("owner_review", "last_opportunity")
    ):
        # Closeout may change the action menu but cannot erase the role or safety context.
        if routing.get("final_choice"):
            common = (
                "Use your private checkout. No network. Claims are not verified facts. " + common
            )
        brief = original_guide if original_guide.startswith("AS:") else ""
        guide = " ".join(
            (
                routing["persistent_role"],
                brief,
                "Reconcile findings and unresolved checks with the current tree. State remaining risks.",
                guide,
            )
        )
    if routing.get("explicit_decline") and routing.get("final_choice"):
        can_submit = state.get("owner_progress", {}).get("changed", True)
        if not can_submit:
            functions.clear()
            cap["finish"] = False
            common = "Final decision. Unchanged checkout. No patch can be submitted."
            state["next_action"] = "Call decline with a reason. There is no change to deliver."
            guide = (
                routing["persistent_role"]
                + " No change from baseline. Decline explicitly. No further actions."
            )
        else:
            guide = guide.replace(
                "To decline submission, give a plain text reason without calling a tool.",
                "To decline, call decline with a reason. Never express refusal inside finish.",
            )
        cap["decline"] = True
        functions.append(
            dict(
                type="function",
                function=dict(
                    name="decline",
                    description="End without submitting. Give a factual reason.",
                    parameters=dict(
                        type="object",
                        properties=dict(reason=dict(type="string", minLength=1)),
                        required=["reason"],
                        additionalProperties=False,
                    ),
                ),
            )
        )
    elif (
        owner
        and routing.get("persistent_role")
        and not state.get("owner_progress", {}).get("changed", True)
    ):
        priority = (
            state.get("next_priority")
            or "No candidate yet. Use the public source to locate and implement a repair."
        )
        state["next_action"] = instruction(cap, ctx["phase"], priority)
        if phase == "owner_review":
            guide = (
                routing["persistent_role"]
                + " "
                + priority
                + " Work on the checkout now. Save time to verify and finish. Do not attempt an empty submission."
            )
    if (
        state.get("test_recovery")
        and not routing.get("final_choice")
        and "public_test" in available
    ):
        state["next_action"] += " " + state["test_recovery"]
    if routing.get("single_goal"):
        # One rendering authority. Capabilities and end-of-budget restrictions survive.
        if routing.get("final_choice"):
            decision = (
                original_guide.split("Current objective: ", 1)[1]
                if cap["finish"]
                else state["next_action"]
            )
            guide = routing["persistent_role"] + " Current objective: " + decision
            state["next_action"] = "Only the offered final choices remain."
        else:
            guide = original_guide
            state["next_action"] = instruction(cap, ctx["phase"], "Follow the current objective.")
            if phase == "owner_review":
                state["time_limit"] = "Owner-only window. Reserve time to submit."
        ctx.pop("reporting", None)
        for field in ("verification_guide", "review_guide"):
            if materials and field in materials:
                materials[field] = materials[field].replace(
                    "Share the first counterexample or blocker promptly.", ""
                )
    if routing.get("solo_baseline") and not routing.get("final_choice"):
        guide = ""
        state["next_action"] = "Use the public checkout. Only finish submits."
        if phase == "owner_review":
            state["next_action"] += " Reserve time to submit."
    routing["capabilities"] = cap
    return "\n".join((header, common, json.dumps(state, ensure_ascii=False), guide))


def check_surface(wire):
    """Check controlled text only. The issue and file contents are untrusted data."""
    functions = {v["function"]["name"]: v["function"] for v in wire["tools"]}
    header, common, body, guide = wire["messages"][-1]["content"].split("\n", 3)
    state = json.loads(body)
    cap = state["capabilities"]
    prose = " ".join(
        [common, guide, state["next_action"], state["coordination"].get("reporting", "")]
    )
    if header != "CURRENT ORGANIZATION" or "exports that checkout immediately" in prose:
        raise ValueError("invalid finish contract")
    if cap["finish"] != ("finish" in functions) or cap["share"] != ("share" in functions):
        raise ValueError("tool availability drift")
    if cap["finish"]:
        fp = functions["finish"]["parameters"]
        if not {"message", "summary"} <= fp["properties"].keys() or "message" not in fp["required"]:
            raise ValueError("finish capability drift")
    props = functions.get("share", {}).get("parameters", {}).get("properties", {})
    if (
        ("reply_to" in prose) != bool(cap["replies"])
        or ("reply_to" in props) != bool(cap["replies"])
        or ("disposition" in props) != bool(cap["replies"])
        or props.get("reply_to", {}).get("enum", []) != list(cap["replies"])
        or props.get("recipient", {}).get("enum", []) != cap["recipients"]
        or not set(cap["replies"].values()) <= set(cap["recipients"])
    ):
        raise ValueError("reply capability drift")
    if not cap["share"] and ("Use share" in prose or "via share" in prose):
        raise ValueError("unavailable share")
    args = functions.get("apply_artifact", {}).get("parameters", {}).get("properties", {})
    if args.get("finding", {}).get("enum", []) != cap["apply_artifact"] or (
        "apply_artifact" in prose
    ) != bool(cap["apply_artifact"]):
        raise ValueError("attachment capability drift")
    return state


def evidence_contract(route):
    """Generate both the on-wire API and the exact pre-SDK validation rules."""
    text = dict(type="string", minLength=1, pattern=r"\S")
    if route.get("evidence_arm") == "pair":
        return None
    if route["independent_gate"]:
        if not route["source_ids"]:
            return None
        name = "record_evidence"
        desc = "Private first inspection only. Use a listed own action ID. This is not a message."
        props = dict(source=dict(type="integer", enum=route["source_ids"]))
        if route["evidence_arm"] == "B2":
            props.update(expected=text, observation=text, hypothesis=text)
        required = list(props)
        if route["evidence_arm"] == "B2":
            optional = dict(type="string")
            props.update(uncertainty=optional, counterexample=optional, confidence=optional)
    else:
        ids = route.get("pending_ids", [])
        if not ids:
            return None
        name = "assess_finding"
        desc = (
            "Optional private comparison. Copy the exact finding ID alone. Put explanations in observation. "
            "changed means your own assessment changed. Do not include a local source. No effect on submission."
        )
        props = dict(
            finding=dict(type="string", enum=ids),
            decision=dict(type="string", enum=["adopt", "reject", "defer", "confirm"]),
            changed=dict(type="boolean"),
            observation=text,
        )
        required = list(props)
    return dict(
        name=name,
        description=desc,
        parameters=dict(
            type="object", properties=props, required=required, additionalProperties=False
        ),
    )


def evidence_error(route, name, args):
    contract = evidence_contract(route)

    def bad(field, expected, retry=True):
        return dict(
            status="rejected",
            error_code="INVALID_" + field.upper(),
            field=field,
            expected=expected,
            retryable=retry,
            state_changed=False,
        )

    if not contract or name != contract["name"]:
        return bad("phase", contract["name"] if contract else "Continue work or finish", False)
    schema = contract["parameters"]
    if not isinstance(args, dict):
        return bad("arguments", "JSON object")
    for key in args:
        if key not in schema["properties"]:
            return bad("extra_field", list(schema["properties"])) | {"field": key}
    for k, p in schema["properties"].items():
        if k not in args and k not in schema["required"]:
            continue
        v = args.get(k)
        if (
            type(v) is not {"string": str, "integer": int, "boolean": bool}[p["type"]]
            or ("enum" in p and v not in p["enum"])
            or ("pattern" in p and not v.strip())
        ):
            return bad(k, p.get("enum", "nonempty text" if p["type"] == "string" else p["type"]))
    return None


def retry_empty_choice(response, cap):
    """Only blank final decisions with a nonempty candidate and no dispatched tool."""
    if not (cap.get("finish") and cap.get("decline")) or response.get("stop"):
        return False
    choices = response.get("choices", [])
    if len(choices) != 1 or choices[0].get("finish_reason") not in ("stop", "length"):
        return False
    msg = choices[0].get("message", {})
    return (
        bool(msg)
        and not any(msg.get(k) for k in ("tool_calls", "function_call", "refusal"))
        and not str(msg.get("content") or "").strip()
    )


def reconsider_decline(response, capabilities):
    """An unexecuted decline on a submittable checkout may be reconsidered exactly once."""
    if not capabilities.get("finish") or not capabilities.get("decline"):
        return False
    choices = response.get("choices", [])
    if len(choices) != 1:
        return False
    calls = choices[0].get("message", {}).get("tool_calls") or []
    return len(calls) == 1 and calls[0].get("function", {}).get("name") == "decline"
