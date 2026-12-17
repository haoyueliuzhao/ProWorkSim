"""Read-only trajectory comparison. Keep raw model inputs and reasoning local."""

import csv
import hashlib
import json
from collections import Counter
from audit_local_v327 import contains
from observe_local_v328r2 import ART, GEN, ROWS, ARMS, WORK, read, lines, unpack
from audit_local_v321 import parse_call
from run_local_v328 import canonical

DEST = ART / "comparison"


def inspect(branch, steps, checks, messages):
    task, arm = branch["task"], branch["arm"]
    d = GEN / arm / task
    ep = d / "episode"
    ids = dict(task=task, arm=arm)
    end = read(d / "endpoints.json")
    lock = read(d / "grade-inputs.json")
    assert (
        hashlib.sha256((ep / "closure/lock.json").read_bytes()).hexdigest()
        == lock["episode_lock"]["sha256"]
    )
    patch = read(d / "prediction.json")["model_patch"]
    for kind in ("code", "delivery"):
        entry = end[kind]
        assert all(entry[k] == v for k, v in lock["endpoints"][kind].items())
        assert entry["patch"] == hashlib.sha256(patch.encode()).hexdigest()
        assert entry["resolved"] == branch[kind] and entry["tree"] == end["code"]["tree"]
    failures = {}
    if patch:
        (report,) = (WORK / "scores" / arm / task).rglob("report.json")
        result = read(report)[task]
        assert result["patch_successfully_applied"] and not result.get("infra_failure")
        assert (
            result["resolved"] == branch["code"]
            and end["delivery"]["status"] == "identical_locked_code"
        )
        failures = {k: r["failure"] for k, r in result["tests_status"].items() if r["failure"]}
    else:
        assert all(
            end[k]["status"] == "empty_candidate" and end[k]["resolved"] is False
            for k in ("code", "delivery")
        )
    activation = read(ep / "activation.json")
    assert activation["status"] == arm
    targets = activation.get("verification_targets") or []
    calls = read(d / "local-calls.json")
    workers = [x for x in calls if x["role"] == "worker"]
    assert sum(c["total_tokens"] for c in calls) == branch["new_tokens"]
    events = lines(ep / "follow-through.jsonl")
    outcomes = read(ep / "boundary.json")["outcomes"]
    sent = []
    log = []
    for ev, o, c in zip(events, outcomes, workers, strict=True):
        path = ep / "api" / c["request"]
        wire = read(path / "http_request.raw")
        response = read(path / "http_response.raw")
        assert response["id"] == c["provider_response_id"]
        org, ctx, val = unpack(wire)
        actor = org["member"]
        assert actor == ev["worker"] == c["member"] == o["worker_id"]
        assert org["organization_version"] == activation["version_after"]
        tool, args = parse_call(response)
        step = ev["step"]
        for msg in sent:
            if (
                actor == msg["recipient"]
                and msg["first_full"] is None
                and contains(wire["messages"], msg["_text"])
            ):
                msg["first_full"] = step
        receipt = o.get("response") or {}
        data = receipt.get("result") or {}
        if tool == "send_message" and receipt.get("ok") and data.get("message_sequence"):
            sent.append(
                dict(
                    **ids,
                    step=step,
                    sender=actor,
                    recipient=args["recipient"],
                    sequence=data["message_sequence"],
                    binding=data["receipt_binding"]["mode"],
                    first_full=None,
                    _text=args["body"],
                )
            )
        check = data.get("versioned_test") or {}
        if check and tool in ("run_tests", "run_patch_review_tests"):
            counts = data["public_diagnostic"]["counts"]
            comparison = check.get("baseline_comparison") or {}
            source = check["source_reference"]
            checks.append(
                dict(
                    **ids,
                    step=step,
                    actor=actor,
                    version=source["version_id"],
                    sequence=check["test_sequence"],
                    selection=json.dumps(check["selection"], sort_keys=True),
                    result=ev["check"],
                    passed=counts["passed"],
                    failed=counts["failed"],
                    errors=counts["errors"],
                    control=comparison.get("status"),
                    control_reason=comparison.get("reason"),
                    on_final_tree=check["tree_hash"] == end["code"]["tree"],
                    on_signer_version=source == end["code"]["source_reference"],
                    matches_reference_source=ev["decision_source_test"],
                )
            )
        targets_seen = org.get("verification_targets") or []
        review = ctx["regression_review"]
        log.append(
            dict(
                **ids,
                step=step,
                actor=actor,
                tool=tool,
                graph=org["organization_version"],
                input_version=ctx["workspace"]["version"]["version_id"],
                after=(ev.get("source") or {}).get("version_id"),
                outcome=receipt.get("worker_state") or o["status"],
                rejection=((receipt.get("error") or {}).get("rejection") or {}).get("code"),
                accepted=receipt.get("ok"),
                target_status="|".join(t["status"] for t in targets_seen),
                target_purpose="|".join(t["purpose"] for t in targets_seen),
                test=ev["check"],
                registration=data.get("check_status") if tool == "record_public_check" else None,
                self_review_text_present=any(
                    "One final self-review is available" in str(m.get("content"))
                    for m in wire["messages"]
                ),
                claimed_test=args.get("test_sequence")
                if tool in ("record_public_check", "complete_evidence")
                else None,
                edited_path=args.get("path")
                if tool in ("replace_file", "write_file", "create_file")
                else None,
                merge_paths=json.dumps(data.get("paths")) if tool == "integrate_patch" else None,
                current_tested=review["current_tested"],
                risks="|".join(x["relation"] for x in review["risks"]),
                risk_receipts="|".join(str(x["sequence"]) for x in review["risks"]),
                changed=ctx["workspace"]["changed_count"],
                tokens=c["total_tokens"],
                team_before=ctx["budget"]["team_before_current_request"],
            )
        )
    assert (
        log[-1]["tool"] == "submit_integration"
        and data["submitted"]
        and data["source_reference"] == end["delivery"]["source_reference"]
    )
    steps.extend(log)
    messages.extend({k: v for k, v in m.items() if k != "_text"} for m in sent)
    reviewer = targets[0]["reviewer"] if targets else None
    review_steps = [r for r in log if r["actor"] == reviewer]
    return dict(
        **ids,
        prior=branch["historical"],
        code=branch["code"],
        delivery=branch["delivery"],
        score=end["code"]["status"],
        official_failed_nodes=failures,
        patch=end["code"]["patch"],
        submitted_tree=end["code"]["tree"],
        empty=not patch,
        operations=branch["operations"],
        first_actor=log[0]["actor"],
        reviewer=reviewer,
        reviewer_turns=len(review_steps),
        target=targets,
        first_stale_visible=next(
            (r["step"] for r in review_steps if "stale" in r["target_status"]), None
        ),
        reference_source_tests=branch["target_tests"],
        after_finish_request=[
            dict(
                actor=r["actor"],
                step=r["step"],
                subsequent_own_steps=[
                    m["step"] for m in log if m["actor"] == r["actor"] and m["step"] > r["step"]
                ],
                subsequent_own_tokens=sum(
                    m["tokens"] for m in log if m["actor"] == r["actor"] and m["step"] > r["step"]
                ),
            )
            for r in log
            if r["outcome"] == "finish_review_pending"
        ],
        merges=branch["merges"],
        submit=dict(
            step=step,
            remaining_before=log[-1]["team_before"],
            version=log[-1]["after"],
            advice=ctx["next_choice"],
            behavior={k: v["status"] for k, v in val["behavior_status"].items()},
            latest_behavior=(val.get("latest") or {}).get("behavior"),
            exact_checks=val["exact_version_checks"],
            empty_warning="EMPTY candidate" in ctx["next_choice"],
            current_tested=review["current_tested"],
            risks=log[-1]["risks"],
        ),
        calls=len(calls),
        workers=len(workers),
        summary_tokens=sum(c["total_tokens"] for c in calls if c["role"] == "condenser"),
        tokens_by_member={
            m: sum(c["total_tokens"] for c in workers if c["member"] == m) for m in branch["turns"]
        },
        new_tokens=branch["new_tokens"],
        logical_tokens=branch["team_tokens"],
        messages=len(sent),
        full_in_recipient_input=sum(m["first_full"] is not None for m in sent),
        risk_turns=sum(bool(r["risks"]) for r in log),
        rejections=sum(r["accepted"] is False for r in log),
        format_feedback=sum(r["outcome"] == "model_format_feedback" for r in log),
    )


def main():
    data = read(WORK / "paired-audit.json")
    by_key = {(x["task"], x["arm"]): x for x in data}
    assert len(data) == len(by_key) == len(ROWS) * len(ARMS)
    rows, steps, checks, messages = [], [], [], []
    for task in ROWS:
        states = [read(GEN / a / task / "episode/restored.json") for a in ARMS]
        assert (
            states[0] == states[1]
            and canonical(states[0])
            == read(ART / "preregistration.json")["restore_controls"][task]["restored_digest"]
        )
        for a in ARMS:
            rows.append(inspect(by_key[task, a], steps, checks, messages))
    totals = {}
    for a in ARMS:
        subset = [r for r in rows if r["arm"] == a]
        totals[a] = {
            k: sum(r[k] for r in subset)
            for k in (
                "code",
                "delivery",
                "empty",
                "calls",
                "workers",
                "summary_tokens",
                "new_tokens",
                "logical_tokens",
                "messages",
                "full_in_recipient_input",
                "risk_turns",
                "rejections",
                "format_feedback",
            )
        }
        totals[a]["checks"] = dict(Counter(x["result"] for x in checks if x["arm"] == a))
    assert sum(r["new_tokens"] for r in rows) == read(GEN / "summary.json")["physical"]["tokens"]
    DEST.mkdir(exist_ok=True)
    for name, items in (("steps", steps), ("tests", checks), ("messages", messages)):
        with (DEST / (name + ".csv")).open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=items[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(items)
    (DEST / "audit.json").write_text(json.dumps(dict(totals=totals, rows=rows), indent=2) + "\n")
    print(totals)


if __name__ == "__main__":
    main()
