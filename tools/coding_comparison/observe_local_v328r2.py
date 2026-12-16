"""Read the continuation receipts without delivering scores to a live agent."""

import json
import sys
import time
from collections import Counter
from run_local_v328 import ROWS, ARMS, CUTS, canonical, read
from run_local_v328r2 import WORK, ART, ORIGINAL
from observe_local_v328 import row, lines
from audit_local_v321 import parse_call

GEN = WORK / "generation"


def inspect(task, arm, final):
    d = GEN / arm / task
    ep = d / "episode"
    rec = row(task, arm, final, generation=GEN)
    if not rec["restored"]:
        return rec
    before = read(ep / "restored.json")
    assert (
        canonical(before)
        == read(ART / "preregistration.json")["restore_controls"][task]["restored_digest"]
    )
    activation = read(ep / "activation.json")
    if not activation:
        return rec
    assert activation["status"] == arm
    rec["operations"] = [v["operation"] for v in activation["completed"]]
    calls = [c for c in read(d / "local-calls.json", []) if c["role"] == "worker"]
    if not final:
        calls = calls[:1]
    steps = []
    history = lines(ep / "follow-through.jsonl")
    for ix, call in enumerate(calls):
        folder = ep / "api" / call["request"]
        req = read(folder / "http_request.raw")
        resp = read(folder / "http_response.raw")
        org, ctx, scope = unpack(req)
        assert (
            org["member"] == call["member"]
            and org["organization_version"] == activation["version_after"]
        )
        assert req["chat_template_kwargs"]["enable_thinking"] and call["thinking"]
        assert call["provider_response_id"] == resp["id"]
        tool, _ = parse_call(resp)
        event = history[ix] if ix < len(history) else {}
        review = ctx["regression_review"]
        step = CUTS[task]["step"] + ix + 1
        if event:
            assert step == event["step"] and event["worker"] == call["member"]
        steps.append(
            dict(
                step=step,
                actor=call["member"],
                tool=tool,
                graph=org["organization_version"],
                before=ctx["workspace"]["version"]["version_id"],
                after=(event.get("source") or {}).get("version_id"),
                ok=event.get("ok"),
                check=event.get("check"),
                cases=event.get("cases"),
                receipt_on_target=event.get("decision_source_test"),
                current_tested=review["current_tested"],
                risks=[
                    dict(
                        sequence=r["sequence"],
                        relation=r["relation"],
                        failed=r["failures"],
                        contrast=r.get("contrast"),
                    )
                    for r in review["risks"]
                ],
                registration_visible=any(
                    t["function"]["name"] == "record_public_check" for t in req["tools"]
                ),
                exact_receipts=scope["exact_receipts"],
                team_before=ctx["budget"]["team_before_current_request"],
                behavior={k: v["status"] for k, v in scope["behavior_status"].items()},
                tokens=call["total_tokens"],
            )
        )
    if steps:
        rec["first_worker"] = steps[0]["actor"]
        rec["worker_rev_verified"] = len(steps)
    if final:
        rec["timeline"] = steps
        rec["termination"] = read(d / "generation-status.json", {}).get("termination")
        rec["risks_seen"] = dict(Counter(r["relation"] for s in steps for r in s["risks"]))
        rec["requests_with_risks"] = sum(bool(s["risks"]) for s in steps)
        rec["submit_attempts_without_current_test"] = sum(
            s["tool"] == "submit_integration" and not s["current_tested"] for s in steps
        )
        rec["prefix"] = 5000000 - rec["remaining_at_start"]
        rec["team_tokens"] = rec["prefix"] + rec["new_tokens"]
        last = next(
            m
            for m in read(ORIGINAL / "comparison/paired.json")["rows"]
            if m["arm"] == arm and m["task"] == task
        )
        rec["historical"] = dict(
            new_tokens=last["new_tokens"], code=last["code"], delivery=last["delivery"]
        )
        if rec["status"] == "closed":
            assert rec["team_tokens"] == read(d / "generation-status.json")["logical_tokens"]
        end = read(d / "endpoints.json", {})
        rec["endpoint_states"] = {k: x.get("status") for k, x in end.items()}
        rec["failure_counts"] = {}
        for k, x in end.items():
            if x.get("status") == "official_report":
                receipt = (
                    WORK / "scores" / arm / task
                    if k == "code"
                    else WORK / "scores" / (arm + "-delivery") / task
                )
                (report,) = receipt.rglob("report.json")
                item = read(report)[task]
                assert item["resolved"] == x["resolved"]
                rec["failure_counts"][k] = {
                    key: len(r["failure"])
                    for key, r in item["tests_status"].items()
                    if r["failure"]
                }
    return rec


def unpack(req):
    last = json.loads(req["messages"][-1]["content"])
    return (
        last["organization_context"],
        last["decision_context"],
        last["task_context"]["validation_scope"],
    )


def main():
    if "--on-completion" in sys.argv:
        while not read(GEN / "summary.json"):
            time.sleep(30)
    final = "--on-completion" in sys.argv or "--final" in sys.argv
    if final:
        assert read(GEN / "summary.json")
    rows = []
    for task in ROWS:
        for arm in ARMS:
            try:
                r = inspect(task, arm, final)
            except Exception as exc:
                r = dict(task=task, arm=arm, audit_error=repr(exc)[:260])
            rows.append(r)
            print(
                json.dumps(
                    {
                        k: v
                        for k, v in r.items()
                        if k not in ("timeline", "actions", "merges", "checkpoint")
                    }
                )
            )
    if final:
        tmp = WORK / "paired-audit.tmp"
        tmp.write_text(json.dumps(rows, indent=2) + "\n")
        tmp.replace(WORK / "paired-audit.json")
        if any("audit_error" in r for r in rows):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
