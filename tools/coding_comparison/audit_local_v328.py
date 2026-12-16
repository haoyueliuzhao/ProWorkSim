"""Read-only audit of v328. Reconcile branch, worker, public-check and official records."""

import csv
import hashlib
import json
from collections import Counter
from run_local_v328 import GEN, ART, WORK, ROWS, ARMS, CUTS, read, canonical
from audit_local_v321 import parse_call
from audit_local_v327 import contains
from observe_local_v328 import lines

DEST = ART / "comparison"
EDIT = {
    "replace_file",
    "write_file",
    "create_file",
    "delete_file",
    "rename_file",
    "integrate_patch",
}


def save(name, rows):
    with (DEST / name).open("w", encoding="utf-8", newline="") as f:
        out = csv.DictWriter(f, fieldnames=rows[0].keys(), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def signature(text):
    return hashlib.sha256(text.encode()).hexdigest()


def verify_start(task):
    seed = read(ART / "preregistration.json")["restore_controls"][task]
    before = [read(GEN / a / task / "episode/restored.json") for a in ARMS]
    assert before[0] == before[1] and canonical(before[0]) == seed["restored_digest"]
    return before[0]


def examine(task, arm, timeline, tests, communications):
    d = GEN / arm / task
    ep = d / "episode"
    site = CUTS[task]
    lock = read(d / "grade-inputs.json")
    end = read(d / "endpoints.json")
    rec = read(d / "generation-status.json")
    assert rec["status"] == "closed" and rec["instance_id"] == task
    assert (
        hashlib.sha256((ep / "closure/lock.json").read_bytes()).hexdigest()
        == lock["episode_lock"]["sha256"]
    )
    assert read(d / "started.json")["checkpoint"] == site["checkpoint"]
    for k in ["code", "delivery"]:
        assert all(end[k][key] == value for key, value in lock["endpoints"][k].items())
        assert signature(read(d / "prediction.json")["model_patch"]) == end[k]["patch"]
    assert end["delivery"]["status"] == "identical_locked_code"
    assert (
        end["code"]["tree"] == end["delivery"]["tree"]
        and end["code"]["resolved"] == end["delivery"]["resolved"]
    )
    score = WORK / "scores" / arm / task
    (report,) = score.rglob("report.json")
    result = read(report)[task]
    assert result["resolved"] == end["code"]["resolved"] == read(score / "score.json")["resolved"]
    assert result["patch_successfully_applied"] and not result.get("infra_failure")
    failures = {k: v["failure"] for k, v in result["tests_status"].items() if v["failure"]}
    activation = read(ep / "activation.json")
    assert activation["status"] == arm
    assert activation["version_before"] == read(ep / "fork.json")["graph"]["version"]
    if arm == "CHANGE":
        original = read(
            WORK.with_name("local-v327")
            / "generation/Q-D"
            / task
            / "episode/decisions"
            / f"{site['step']:04d}"
            / "decision.json"
        )
        assert all(
            activation.get(k) == original.get(k)
            for k in ("completed", "after", "verification_targets", "version_after")
        )
    else:
        assert (
            not activation["completed"]
            and activation["version_after"] == activation["version_before"]
        )
    events = lines(ep / "follow-through.jsonl")
    calls = read(d / "local-calls.json")
    workers = [c for c in calls if c["role"] == "worker"]
    outcomes = read(ep / "boundary.json")["outcomes"]
    assert sum(c["total_tokens"] for c in calls) == rec["new_tokens"] <= site["remaining"]
    assert rec["new_tokens"] + 5000000 - site["remaining"] == rec["logical_tokens"]
    assert all(c["role"] in ["worker", "condenser"] and c["thinking"] for c in calls)
    seen = {}
    messages = []
    ledger = []
    changes = {}
    roles = {}
    for i, (event, out, c) in enumerate(
        zip(events, outcomes, workers, strict=True), site["step"] + 1
    ):
        request = ep / "api" / c["request"]
        wire = read(request / "http_request.raw")
        reply = read(request / "http_response.raw")
        assert reply["id"] == c["provider_response_id"]
        tool, args = parse_call(reply)
        body = json.loads(wire["messages"][-1]["content"])
        org = body["organization_context"]
        member = org["member"]
        assert member == c["member"] == event["worker"] == out["worker_id"] and event["step"] == i
        assert org["organization_version"] == activation["version_after"]
        roles.setdefault(
            member,
            [(a["package"]["id"], a["member_assignment"]["duties"]) for a in org["assignments"]],
        )
        ctx = body["decision_context"]
        val = body["task_context"]["validation_scope"]
        review = ctx["verification_review"]
        response = out.get("response") or {}
        data = response.get("result") or {}
        ok = response.get("ok") is True
        msg_ids = []
        for m in messages:
            if m["recipient"] == member:
                if m["first_possible"] is None:
                    m["first_possible"] = i
                if contains(wire["messages"], m["_body"]):
                    if m["first_full"] is None:
                        m["first_full"] = i
                    msg_ids.append(str(m["sequence"]))
                    if tool == "submit_integration":
                        m["full_at_submit"] = True
        if ok and tool == "send_message" and data.get("message_sequence"):
            messages.append(
                dict(
                    task=task,
                    arm=arm,
                    step=i,
                    sender=member,
                    recipient=args["recipient"],
                    sequence=data["message_sequence"],
                    binding=data["receipt_binding"]["mode"],
                    first_possible=None,
                    first_full=None,
                    full_at_submit=False,
                    body_sha256=signature(args["body"]),
                    _body=args["body"],
                )
            )
        ref = event.get("source") or {}
        h = data.get("files_sha256")
        back = None
        if tool in EDIT and ok and h:
            key = (member, h, data.get("entry_metadata_sha256"))
            back = seen.get(key)
            seen[key] = i
            changes[i] = dict(
                actor=member, version=ref["version_id"], files=h, metadata=key[-1], prior_same=back
            )
        test = data.get("versioned_test") or {}
        if ok and tool == "run_tests":
            diag = data["public_diagnostic"]
            tests.append(
                dict(
                    task=task,
                    arm=arm,
                    step=i,
                    actor=member,
                    version=ref["version_id"],
                    sequence=test["test_sequence"],
                    selection=json.dumps(test["selection"], sort_keys=True),
                    execution=test["execution_status"],
                    diagnostic=diag["state"],
                    cases=diag["counts"]["tests_run"],
                    failures=diag["counts"]["failed"],
                    semantic=test["semantic_status"],
                    baseline_comparison=(test.get("baseline_comparison") or {}).get("status"),
                    baseline_source=(test.get("baseline_comparison") or {}).get("source"),
                    target=event["decision_source_test"],
                    on_final_tree=test["tree_hash"] == end["code"]["tree"],
                )
            )
        literal = decoded = None
        if not ok and tool == "replace_file" and "\\n" in args.get("old", ""):
            original = ctx["workspace"]["version"]
            (ver,) = (
                ep
                / "prepared/world/control/versions"
                / original["object_id"]
                / original["version_id"]
            ).glob("*.json")
            text = read(ver)["files"][args["path"]]
            literal = text.count(args["old"])
            decoded = text.count(args["old"].replace("\\n", "\n"))
        row = dict(
            task=task,
            arm=arm,
            step=i,
            actor=member,
            graph=org["organization_version"],
            tool=tool,
            status=out["status"],
            ok=ok,
            tokens=c["total_tokens"],
            input_version=ctx["workspace"]["version"]["version_id"],
            version_after=ref.get("version_id"),
            file=args.get("path"),
            back_to_step=back,
            actual_matches=literal,
            only_newline_decoded_matches=decoded,
            seen_7_of_9_warning=contains(wire["messages"], "7/9 FAILED")
            if task.endswith("-13328")
            else None,
            issue_fix_at_input=contains(
                wire["messages"], "Add explicit dtype conversion in HuberRegressor.fit()"
            )
            if task.endswith("-13328")
            else None,
            code_at_fit_proposed="X.dtype == bool" in args.get("new", "")
            or "X.astype(np.float64)" in args.get("new", "")
            if task.endswith("-13328") and tool == "replace_file"
            else None,
            full_messages=" ".join(msg_ids),
            test_sequence=test.get("test_sequence"),
            rejection=(response.get("error") or {}).get("rejection", {}).get("code"),
            exact_checks=" ".join(str(k) for k in val["exact_receipts"]),
            unmatched_failures=" ".join(map(str, val["unmatched_failures"])),
            contrast=" ".join(z for t in val["exact_version_checks"] for z in t["contrast"]),
            latest_diagnostic=" ".join(
                str(t["sequence"]) + "-" + t["state"] for t in review["diagnostics"]
            ),
            team_before=ctx["budget"]["team_before_current_request"],
            submission_decision=ctx["budget"]["submission_decision"],
        )
        ledger.append(row)
    assert ledger[-1]["tool"] == "submit_integration" and ledger[-1]["ok"]
    timeline.extend(ledger)
    communications.extend({k: y for k, y in m.items() if k != "_body"} for m in messages)
    raw = lines(ep / "actor/case-stream.jsonl")
    by_case = {}
    for case in raw:
        by_case.setdefault(str(case["call"]), {})[case["node"]] = case["status"]
    case_diff = []
    if len(by_case) > 1:
        left, right = by_case.values()
        if left.keys() == right.keys():
            case_diff = [k for k, x in left.items() if x == "passed" and right[k] == "failed"]
    return dict(
        arm=arm,
        paired_pass_to_failure=case_diff,
        task=task,
        restored=site["checkpoint"],
        after_step=site["step"],
        operations=activation["completed"],
        first_actor=ledger[0]["actor"],
        initial_duties=roles,
        code=end["code"]["resolved"],
        delivery=end["delivery"]["resolved"],
        patch=end["code"]["patch"],
        official_failures=failures,
        original_scoring_issue=read(d / "endpoints-before-python-recovery.json")["code"]["reason"],
        termination=rec["termination"],
        calls=len(calls),
        turns=Counter(c["member"] for c in workers),
        tokens_by_member=Counter(
            {k: sum(c["total_tokens"] for c in workers if c["member"] == k) for k in roles}
        ),
        input_tokens=sum(c["input_tokens"] for c in calls),
        output_tokens=sum(c["output_tokens"] for c in calls),
        summary_tokens=sum(c["total_tokens"] for c in calls if c["role"] == "condenser"),
        new_tokens=rec["new_tokens"],
        team_tokens=rec["logical_tokens"],
        writes=changes,
        public_nodes=by_case,
        behavior_at_submit=val["behavior_status"],
        messages=len(messages),
        presented=sum(bool(m["first_full"]) for m in messages),
    )


def main():
    DEST.mkdir(exist_ok=True)
    timeline = []
    tests = []
    messages = []
    cases = []
    for task in ROWS:
        verify_start(task)
        for arm in ARMS:
            cases.append(examine(task, arm, timeline, tests, messages))
    groups = {}
    for arm in ARMS:
        batch = [r for r in cases if r["arm"] == arm]
        groups[arm] = {
            k: sum(r[k] for r in batch)
            for k in (
                "code",
                "delivery",
                "calls",
                "new_tokens",
                "input_tokens",
                "output_tokens",
                "summary_tokens",
                "team_tokens",
                "messages",
                "presented",
            )
        }
    assert (
        sum(x["new_tokens"] for x in groups.values())
        == read(GEN / "summary.json")["physical"]["tokens"]
    )
    save("timeline.csv", timeline)
    save("checks.csv", tests)
    save("messages.csv", messages)
    (DEST / "paired.json").write_text(json.dumps(dict(groups=groups, rows=cases), indent=2) + "\n")
    print(groups)


if __name__ == "__main__":
    main()
