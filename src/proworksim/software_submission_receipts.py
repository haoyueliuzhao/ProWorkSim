"""Join actual model decisions to validation and execution by call ID, once at closeout."""

from collections import Counter
import json


def submission_receipts(path):
    if not path.is_file():
        return dict(available=False, attempts=[], counts={})
    attempts = {}
    incomplete = False
    with path.open() as stream:
        for line in stream:
            if not any(
                tag in line for tag in ('"model_response"', '"model_format_error"', '"tool_call"')
            ):
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                incomplete = True
                continue
            p = event["payload"]
            if event["kind"] == "model_response":
                choices = (p.get("response") or {}).get("choices") or []
                calls = (choices[0]["message"].get("tool_calls") or []) if choices else []
                if any(c.get("function", {}).get("name") == "submit_integration" for c in calls):
                    attempts[p["call_id"]] = dict(
                        call=p["call_id"],
                        actor=p["worker_id"],
                        opportunity=p["opportunity_id"],
                        intent_recorded=True,
                        status="intent_only",
                    )
            elif event["kind"] == "model_format_error" and p.get("call_id") in attempts:
                attempts[p["call_id"]].update(
                    status="format_rejected", diagnostics=p.get("parse_diagnostics")
                )
            elif event["kind"] == "tool_call" and p.get("action") == "submit_integration":
                call = p["model_call_id"]
                entry = attempts.setdefault(
                    call,
                    dict(
                        call=call,
                        actor=event.get("worker_id"),
                        opportunity=p["opportunity_id"],
                        intent_recorded=False,
                    ),
                )
                response = p.get("response") or {}
                result = response.get("result") or {}
                if (
                    response.get("ok") is True
                    and isinstance(result, dict)
                    and result.get("delivery_id")
                ):
                    entry.update(
                        status="accepted",
                        delivery=result["delivery_id"],
                        source=result.get("source_reference"),
                    )
                elif response.get("ok") is False:
                    entry.update(status="executor_rejected", error=response.get("error"))
                else:
                    entry.update(status="execution_unconfirmed")
    return dict(
        available=True,
        incomplete=incomplete,
        attempts=list(attempts.values()),
        counts=dict(Counter(a["status"] for a in attempts.values())),
    )
