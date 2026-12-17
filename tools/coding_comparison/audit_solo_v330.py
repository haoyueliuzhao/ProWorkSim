"""Offline v330 solo comparison. Reads saved tool events, never reruns or scores a model."""

from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/local-v330r1/solo-comparison.json"
EDITS = {
    "replace_file",
    "write_file",
    "create_file",
    "delete_file",
    "rename_file",
    "integrate_patch",
}
TESTS = {"run_tests", "run_patch_review_tests"}


def read(path):
    return json.loads(path.read_bytes())


def folder(version, arm, task):
    base = ROOT / f"runs/local-v{version}/generation/Q-{arm}" / task
    if version == 330 and (task, arm) in REPAIRS:
        assert read(base / "generation-status.json")["status"] == "technical_unknown"
        return ROOT / "runs/local-v330r1/generation/osa-local-v330" / f"Q-{arm}" / task
    return base


REPAIRS = {(r["task"], r["arm"][-1]) for r in read(OUT.with_name("plan.json"))["jobs"]}


def solo(ep, calls, events, issue):
    workers = [c for c in calls if c["role"] == "worker"]
    assert len(workers) == len(events)
    malformed = []
    observed = 0
    last_view = None
    for i, (c, event) in enumerate(zip(workers, events, strict=True), 1):
        p = ep / "api" / c["request"]
        w = read(p / "http_request.raw")
        if any(
            json.dumps(issue, ensure_ascii=False)[1:-1] in str(m["content"]) for m in w["messages"]
        ):
            observed += 1
        last_view = json.loads(w["messages"][-1]["content"])["decision_context"]
        if event["status"] != "model_format_feedback":
            continue
        choices = read(p / "http_response.raw")["choices"][0]["message"].get("tool_calls") or []
        fn = choices[0]["function"] if len(choices) == 1 else {}
        try:
            args = json.loads(fn.get("arguments", "{}"))
        except ValueError:
            args = {}
        lines = args.get("max_lines") if isinstance(args, dict) else None
        malformed.append(
            dict(step=i, name=fn.get("name"), max_lines=lines, tokens=c["total_tokens"])
        )
    return dict(
        raw_issue_visible=observed,
        malformed=malformed,
        submit_advice=last_view["next_choice"],
        max_prompt=max(x["input_tokens"] for x in workers),
        reasoning_only=sum(bool(x.get("reasoning_only")) for x in workers),
        summary_calls=sum(x["role"] == "condenser" for x in calls),
    )


def row(version, arm, task):
    b = folder(version, arm, task)
    ep = b / "episode"
    c = read(b / "local-calls.json")
    r = read(b / "generation-status.json")
    assert r["status"] == "closed"
    e = read(b / "endpoints.json")
    final = e["code"]["tree"]
    events = [
        x
        for x in read(ep / "boundary.json")["outcomes"]
        if x["status"] not in ("team_budget_exhausted", "model_budget_exhausted")
    ]
    tests = []
    changes = []
    rejected = []
    last_submit = None
    for i, x in enumerate(events, 1):
        act = (x.get("decision") or {}).get("action")
        reply = x.get("response") or {}
        if reply.get("ok") and act in EDITS:
            changes.append(i)
        if reply.get("ok") and act == "submit_integration":
            last_submit = i
        if act not in TESTS:
            continue
        t = (reply.get("result") or {}).get("versioned_test")
        if not t:
            rejected.append(
                dict(step=i, reason=str((reply.get("error") or {}).get("message", ""))[:150])
            )
            continue
        tests.append(
            dict(
                step=i,
                actor=x["worker_id"],
                state=t["diagnostic"]["state"],
                cases=t.get("executed_case_count"),
                on_final=t["tree_hash"] == final,
            )
        )
    final_checks = [x for x in tests if x["on_final"] and (x["cases"] or 0) > 0]
    row = dict(
        version=version,
        task=task,
        arm=arm,
        origin="recovery" if version == 330 and (task, arm) in REPAIRS else "original",
        code=e["code"]["resolved"],
        submitted=bool(e["delivery"]["tree"]),
        correct_delivery=e["delivery"]["resolved"],
        token=r["logical_tokens"],
        worker_calls=sum(x["role"] == "worker" for x in c),
        termination=r["termination"],
        edits=changes,
        submit_step=last_submit,
        tests=tests,
        rejected_tests=rejected,
        final_counted=bool(final_checks),
        final_green=any(x["state"] == "PASSED" for x in final_checks),
        paths=[
            s[6:] for s in (b / "locked.patch").read_text().splitlines() if s.startswith("+++ b/")
        ],
    )
    if arm == "S":
        issue = read(ROOT / f"artifacts/local-v{version}/inputs/{task}.json")["issue"]
        row.update(solo(ep, c, events, issue))
    return row


def summary(rows):
    def count(k):
        return sum(int(r[k]) for r in rows)

    result = dict(
        n=len(rows),
        passed=count("code"),
        delivered=count("submitted"),
        correct=count("correct_delivery"),
        mean_tokens=round(count("token") / len(rows)),
        workers=count("worker_calls"),
        at_limit=sum("budget" in r["termination"] for r in rows),
        tasks_receipted=sum(bool(r["tests"]) for r in rows),
        final_counted=count("final_counted"),
        final_green=count("final_green"),
        test_receipts=sum(len(r["tests"]) for r in rows),
        rejected_tests=sum(len(r["rejected_tests"]) for r in rows),
    )
    if rows[0]["arm"] == "S":
        malformed = [m for r in rows for m in r["malformed"]]
        result.update(
            format_rejections=len(malformed),
            format_tokens=sum(m["tokens"] for m in malformed),
            over_limit=sum(
                m["name"] == "read_file" and (m["max_lines"] or 0) > 180 for m in malformed
            ),
            raw_issue_visible=count("raw_issue_visible"),
            reasoning_only=count("reasoning_only"),
            max_prompt=max(r["max_prompt"] for r in rows),
        )
    return result


def diagnostic():
    task = "django__django-11179"
    ep = folder(330, "S", task) / "episode"
    resp = read(ep / "public-test-rpc/test-0001/response.json")
    stdout = resp["groups"]["public_repository_tests"]["output"]
    marker = "test_do_nothing_qscount"
    assert "FAIL: " + marker in stdout
    calls = [x for x in read(ep.parent / "local-calls.json") if x["role"] == "worker"]
    follow = [read(ep / "api" / x["request"] / "http_request.raw")["messages"] for x in calls[15:]]
    obs = next(
        json.loads(m["content"])["result"]
        for m in follow[0]
        if m["role"] == "tool" and "paged-public-test-feedback" in m["content"]
    )
    return dict(
        stdout_summary=re.findall(r"(?m)^Ran .*|^FAILED \(.*", stdout)[-2:],
        case=marker,
        missing_framework_report=resp["test_evidence"]["error"],
        tool_state=obs["case_status"],
        pages=obs["total_pages"],
        first_page_characters=len(obs["page"]["text"]),
        diagnostic_count=obs["stdout_count_diagnostic"],
        case_in_next_worker_inputs=[marker in str(m) for m in follow],
    )


def message_check(task, edit_step, messages):
    base = folder(330, "D", task)
    ep = base / "episode"
    actions = read(ep / "boundary.json")["outcomes"]
    calls = [x for x in read(base / "local-calls.json") if x["role"] == "worker"]
    edit = actions[edit_step - 1]
    assert edit["decision"]["action"] == "replace_file" and edit["response"]["ok"]
    findings = []
    for step in messages:
        r = actions[step - 1]
        args = r["decision"]["arguments"]
        receiver = args["recipient"]
        assert receiver == edit["worker_id"]
        result = r["response"]["result"]

        def visible(i):
            w = read(ep / "api" / calls[i - 1]["request"] / "http_request.raw")
            return args["body"][:39] in str(w["messages"])

        shown = next(
            (
                i
                for i in range(step + 1, edit_step + 1)
                if calls[i - 1]["member"] == receiver and visible(i)
            ),
            None,
        )
        findings.append(
            dict(
                sender=r["worker_id"],
                receiver=receiver,
                step=step,
                routed=result.get("message_sequence"),
                channel=(result.get("channel_request") or {}).get("status"),
                first_prefix_in_receiver_input_through_edit=shown,
            )
        )
    return dict(
        task=task,
        edit_step=edit_step,
        path=edit["decision"]["arguments"]["path"],
        messages=findings,
    )


def main():
    data = []
    groups = {}
    for version, arms in [(327, "SKID"), (330, "SKID")]:
        tasks = read(ROOT / f"artifacts/local-v{version}/protocol.json")["pilot"]
        for arm in arms:
            rows = [row(version, arm, t) for t in tasks]
            data.extend(rows)
            groups[str(version) + arm] = summary(rows)
    print(json.dumps(groups, indent=2))
    OUT.write_text(
        json.dumps(
            dict(
                groups=groups,
                feedback_check=diagnostic(),
                peer_traces=[
                    message_check("pydata__xarray-7233", 77, [51, 64]),
                    message_check("sphinx-doc__sphinx-7454", 54, [43, 48]),
                ],
                episodes=data,
            ),
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
