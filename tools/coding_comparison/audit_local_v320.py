"""Read-only v320 audit of the first two stages. Never alters the recorded endpoints."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/coding-baselines-25-20261130"
GEN = RUN / "generation/osa-local-v320"
DEST = ROOT / "artifacts/local-v320"
LOOK = {"read_file", "search_file", "search_repository", "list_files"}
EDITS = {
    "write_file",
    "replace_file",
    "create_file",
    "delete_file",
    "rename_file",
    "integrate_patch",
}
A = "member_001"
B = "member_002"


def read(p):
    return json.loads(p.read_bytes())


def inspect(d):
    ep = d / "episode"
    ledger = read(d / "local-calls.json")
    end = read(d / "endpoints.json")
    status = read(d / "generation-status.json")
    boundary = read(ep / "boundary.json")
    outcomes = [
        (i, r)
        for i, r in enumerate(boundary["outcomes"], 1)
        if r["status"] not in ("team_budget_exhausted", "model_budget_exhausted")
    ]
    workers = [c for c in ledger if c["role"] == "worker"]
    assert status["logical_tokens"] == sum(c["total_tokens"] for c in ledger)
    counts = Counter()
    per = defaultdict(Counter)
    seen = set()
    lookups = defaultdict(set)
    messages = []
    changes = []
    checks = []
    late = []
    trail = []
    for c in ledger:
        counts[c["member"] + "_tokens"] += c["total_tokens"]
        counts["input"] += c["input_tokens"]
        counts["output"] += c["output_tokens"]
        if c["role"] == "condenser":
            counts["summary_tokens"] += c["total_tokens"]
    for (step, res), c in zip(outcomes, workers, strict=True):
        member = c["member"]
        assert res["worker_id"] == member
        path = ep / "api" / c["request"]
        q = read(path / "http_request.raw")
        reply = read(path / "http_response.raw")
        assert reply["id"] == c["provider_response_id"]
        options = {t["function"]["name"] for t in q["tools"]}
        msg = reply["choices"][0]["message"]
        fns = [t["function"] for t in msg.get("tool_calls") or []]
        name = fns[0]["name"] if len(fns) == 1 else "other"
        try:
            args = json.loads(fns[0]["arguments"]) if len(fns) == 1 else {}
        except ValueError:
            args = {}
        if not isinstance(args, dict):
            args = {}
        body = json.loads(q["messages"][-1]["content"])
        ctx = body["decision_context"]
        org = body["organization_context"]
        assert org["member"] == member and org["final_signer"] == A
        assert member != A or "submit_integration" in options
        counts["worker_calls"] += 1
        per[member][name] += 1
        result = res.get("response") or {}
        ok = result.get("ok") is True
        data = result.get("result") or {}
        if res["status"] == "model_format_feedback":
            counts["format"] += 1
        if result.get("ok") is False:
            counts["refused"] += 1
        if name in LOOK:
            counts["lookup"] += 1
            counts["lookup_tokens"] += c["total_tokens"]
            # Only compare successful lookups of the exact source version with identical arguments.
            if ok and data.get("source_reference"):
                key = json.dumps([name, args], sort_keys=True)
                stamp = (member, key, json.dumps(data["source_reference"], sort_keys=True))
                if stamp in seen:
                    counts["repeat_lookup"] += 1
                    counts["repeat_tokens"] += c["total_tokens"]
                seen.add(stamp)
                lookups[member].add(key)
        if name in EDITS and ok:
            changes.append(
                dict(
                    step=step,
                    who=member,
                    tool=name,
                    path=args.get("path"),
                    version=data.get("source_reference"),
                )
            )
        if name == "send_message":
            state = (
                "delivered"
                if data.get("message_sequence")
                else "pending"
                if data.get("channel_request")
                else "rejected"
            )
            messages.append(
                dict(
                    step=step,
                    who=member,
                    target=args.get("recipient"),
                    task=args.get("task_id"),
                    state=state,
                    channels=org["channels"],
                    next_action=data.get("next_action"),
                )
            )
            counts["msg_" + state] += 1
        if name in ("handoff_patch", "integrate_patch", "adopt_evidence", "complete_evidence"):
            counts[name + "_attempt"] += 1
            if ok and not data.get("channel_request"):
                counts[name + "_accepted"] += 1
        if name == "run_tests":
            counts["test_attempts"] += 1
            counts["test_tokens"] += c["total_tokens"]
            count = (data.get("counts") or {}).get("tests_run")
            executed = data.get("executed") is True
            if executed:
                counts["executed_tests"] += 1
            if executed and count and count > 0:
                counts["positive_case_runs"] += 1
            checks.append(
                dict(
                    step=step,
                    who=member,
                    executed=executed,
                    cases=count,
                    version=data.get("source_reference"),
                    error=(result.get("error") or {}).get("message"),
                )
            )
        if name == "submit_integration":
            counts["submit_attempts"] += 1
            if ok:
                counts["submit_ok"] += 1
        if member == A:
            counts["signer_calls"] += 1
            trail.append(name)
            if ctx["budget"]["submission_decision"]:
                late.append(
                    dict(
                        step=step,
                        tool=name,
                        explicit="submit_integration" in ctx.get("next_choice", ""),
                        before=ctx["budget"]["team_before_current_request"],
                    )
                )
                counts["signer_alerts"] += 1
                counts["alert_lookup"] += int(name in LOOK)
    counts["cross_member_common_lookup_keys"] = len(lookups[A] & lookups[B])
    counts["tokens"] = status["logical_tokens"]
    counts["empty"] = int(end["code"]["empty"])
    counts["budget_stop"] = int(status["termination"] == "budget_boundary_without_delivery")
    counts["code_pass"] = int(end["code"]["resolved"] is True)
    counts["correct_delivery"] = int(end["delivery"]["resolved"] is True)
    counts["unresolved_grading"] = int(end["code"]["resolved"] is None)
    counts["no_signer_edit"] = int(not any(a["who"] == A for a in changes))
    return dict(
        task=d.name,
        arm=d.parent.name,
        counts=dict(counts),
        per_member=per,
        termination=status["termination"],
        code=end["code"]["resolved"],
        delivery=end["delivery"]["resolved"],
        signer_tail=trail[-5:],
        alerts=late,
        changes=changes,
        messages=messages,
        tests=checks,
    )


def verify_import_failure(arm, iid):
    d = GEN / arm / iid
    end = read(d / "endpoints.json")
    patch = (d / "locked.patch").read_bytes()
    labels = ["code"]
    if end["delivery"]["tree"]:
        assert end["code"]["tree"] == end["delivery"]["tree"]
        labels.append("delivery")
    target, reason = {
        "sympy__sympy-13031": (
            "sympy/matrices/common.py",
            "SyntaxError: unexpected EOF while parsing",
        ),
        "sympy__sympy-14248": (
            "sympy/matrices/expressions/matexpr.py",
            "NameError: name 'Add' is not defined",
        ),
        "django__django-11163": ("django/forms/models.py", "IndentationError: unexpected indent"),
    }[iid]
    boundary = read(d / "episode/boundary.json")
    writes = []
    for i, c in enumerate((x for x in read(d / "local-calls.json") if x["role"] == "worker"), 1):
        if c["member"] != A:
            continue
        path = d / "episode/api" / c["request"]
        message = read(path / "http_response.raw")["choices"][0]
        for call in message["message"].get("tool_calls") or []:
            if call["function"]["name"] != "write_file":
                continue
            args = json.loads(call["function"]["arguments"])
            outcome = boundary["outcomes"][i - 1].get("response") or {}
            if args.get("path") != target or not outcome.get("ok"):
                continue
            text = args["text"]
            writes.append(
                dict(
                    step=i,
                    lines=len(text.splitlines()),
                    finish=message["finish_reason"],
                    output_tokens=c["output_tokens"],
                    source=outcome["result"]["source_reference"],
                )
            )
            if iid.endswith("13031") and i == 64:
                msg = read(path / "http_request.raw")["messages"][46]
                assert msg["role"] == "tool"
                page = json.loads(msg["content"])["result"]
                deleted = "\n".join(
                    line[1:] for line in page["text"].splitlines()[3:] if line.startswith("-")
                )
                assert text == "r" + deleted + "\n" and page["next_cursor"]
                writes[-1]["matches_deleted_text_of_diff_except_leading_r_and_newline"] = {
                    k: page[k] for k in ("start_character", "end_character", "total_characters")
                }
    assert writes[-1]["source"] == end["code"]["source_reference"]
    records = []
    for k in labels:
        receipt = ROOT / end[k]["receipt"]
        assert end[k]["resolved"] is None and hashlib.sha256(patch).hexdigest() == end[k]["patch"]
        (report,) = receipt.parent.rglob("report.json")
        raw = read(report)[iid]
        folder = report.parent
        log = (folder / "run_instance.log").read_text()
        output = (folder / "test_output.txt").read_text()
        assert (folder / "patch.diff").read_bytes() == patch
        assert raw["infra_failure"] is False and raw["resolved"] is False
        assert (
            "Applied patch " + target + " cleanly." in log
            and reason in output
            and ">>>>> Test Exit Code: 1" in output
        )
        records.append(
            dict(
                endpoint=k,
                official=raw,
                error=reason,
                path=str(report.relative_to(ROOT)),
                sha256=end[k]["patch"],
            )
        )
    return dict(arm=arm, writes=writes, receipts=records)


def main():
    tasks = read(DEST / "protocol.json")["pilot"]
    rows = []
    groups = {}
    for arm in ["G-S", "Q-S", "G-K", "Q-K"]:
        totals = Counter()
        for task in tasks:
            d = GEN / arm / task
            if not (d / "endpoints.json").exists():
                continue
            row = inspect(d)
            rows.append(row)
            totals.update(row["counts"])
            totals["episodes"] += 1
        groups[arm] = dict(totals)
    review = {
        row["task"]: verify_import_failure(row["arm"], row["task"])
        for row in rows
        if row["code"] is None
    }
    (DEST / "single-pair-audit.json").write_text(
        json.dumps(
            dict(groups=groups, rows=rows, grading_review=review), indent=2, ensure_ascii=False
        )
        + "\n"
    )
    for arm, count in groups.items():
        print(arm, count)


if __name__ == "__main__":
    main()
