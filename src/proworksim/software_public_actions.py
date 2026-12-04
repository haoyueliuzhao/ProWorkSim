"""Project facts from a native worker receipt for the anomaly observer, before or after a run."""

from collections.abc import Mapping


def _map(value):
    return value if isinstance(value, Mapping) else {}


def _scalar(value):
    if type(value) in (bool, int):
        return value
    if isinstance(value, str) and value:
        return value[:220]
    return None


def public_action(outcome, step):
    """Never copy messages, proposed code, raw error text or private logs into the project graph."""
    decision = _map(outcome.get("decision"))
    args = _map(decision.get("arguments"))
    reply = _map(outcome.get("response"))
    result = _map(reply.get("result"))
    ok = reply.get("ok")
    name = decision.get("action") or "no_tool"
    event = dict(
        id=f"e{step}",
        step=step,
        actor=outcome.get("worker_id") or "unknown",
        tool=name,
        status="ok" if ok is True else "refused" if ok is False else "unknown",
    )
    if (command := _scalar(reply.get("command_id"))) is not None:
        event["command_id"] = command
    for field in (
        "task_id",
        "package",
        "patch_id",
        "object_id",
        "version_id",
        "report_id",
        "recipient",
        "to_member",
        "peer",
        "reviewer",
        "producer",
        "owner",
        "decision",
        "new_owner",
        "upstream",
        "downstream",
        "path",
    ):
        if (value := _scalar(args.get(field, result.get(field)))) is not None:
            event[field] = value
    if "path" not in event and (path := _scalar(args.get("source_path"))):
        event["path"] = path
    if isinstance(args.get("task_ids"), list):
        event["task_ids"] = [t for t in args["task_ids"] if isinstance(t, str) and t][:12]
    readiness = result
    if ok is False:
        error = _map(reply.get("error"))
        native = _map(error.get("rejection"))
        chosen = next(
            (
                (source, value)
                for source, value in (
                    ("response.error.rejection.code", native.get("code")),
                    ("response.error.code", error.get("code")),
                    ("response.error.type", error.get("type")),
                )
                if isinstance(value, str) and value
            ),
            ("unspecified", "unspecified"),
        )
        event.update(error_source=chosen[0], error=chosen[1][:120])
        if (family := _scalar(error.get("type"))) is not None:
            event["exception_family"] = family
        if chosen[0] == "response.error.rejection.code":
            if (category := _scalar(native.get("category"))) is not None:
                event["rejection_category"] = category
            context = _map(native.get("context"))
            readiness = _map(context.get("readiness")) or result
            if (
                chosen[1] == "graph_authority"
                and (version := _scalar(context.get("version"))) is not None
            ):
                event["organization_version"] = version
    if readiness.get("ready") is True or readiness.get("ready") is False:
        event["ready"] = readiness["ready"]
        for field in ("task_id", "owner", "reviewer", "work_epoch"):
            if (value := _scalar(readiness.get(field))) is not None:
                # Returned ownership and readiness belong to the inspected package, not to a requested new owner.
                event[field] = value
        if not readiness["ready"]:
            event["not_ready"] = True
            gaps = readiness.get("gaps")
            event["gaps"] = (
                [x["kind"] for x in gaps if isinstance(x, dict) and isinstance(x.get("kind"), str)][
                    :12
                ]
                if isinstance(gaps, list)
                else []
            )
    if name in {"run_tests", "run_patch_review_tests"}:
        event["selection"] = dict(_map(args.get("selection")))
        event["executed"] = ok is True and result.get("executed") is True
        if event["executed"]:
            if type(result.get("passed")) is bool:
                event["test_passed"] = result["passed"]
            if result.get("validation_status") or "test_passed" in event:
                event["test_status"] = result.get("validation_status") or (
                    "passed" if result["passed"] else "failed"
                )
    journal = _map(result.get("versioned_test"))
    source = _map(
        journal.get("source_reference") or result.get("source_reference") or result.get("identity")
    )
    if source.get("object_id") and source.get("version_id"):
        event["version"] = f"{source['object_id']}/{source['version_id']}"
    if journal.get("tree_hash"):
        event["tree"] = journal["tree_hash"]
    # Newer harnesses may accept a request for a channel while the message itself is still undelivered.
    channel = _map(result.get("channel_request"))
    request = channel or _map(result.get("strategy_request"))
    if request.get("status"):
        event["request_status"] = _scalar(request["status"])
    if channel or result.get("delivered") is False:
        event["delivered"] = result.get("delivered") is True
    elif result.get("message_sequence") or result.get("handoff_sequence"):
        event["delivered"] = True
    if ok is True:
        if name in {"accept_transfer", "begin_work", "work_readiness"} and isinstance(
            result.get("owner"), str
        ):
            event["observed_owner"] = result["owner"]
        if name == "integrate_patch":
            event["patch_adopted"] = (
                type(result.get("conflict_count")) is int
                and result["conflict_count"] == 0
                or result.get("artifact_already_integrated") is True
            )
        if name == "org_review_patch" and result.get("review_id"):
            event["review_executed"] = True
        if name == "add_collaboration" and result.get("message_and_handoff_enabled") is True:
            event["channel_opened"] = True
        if (
            name == "assign_verification"
            and result.get("event_sequence")
            and result.get("reviewer")
        ):
            event["assigned_reviewer"] = _scalar(result["reviewer"])
        if name in {"complete_work", "complete_evidence"} and result.get("event_sequence"):
            event["completed_work"] = True
    return event
