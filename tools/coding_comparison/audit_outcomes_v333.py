"""Read actual prompts, action receipts and independent grades. Never generate, edit or rescore a candidate."""

import csv
from collections import Counter
from hashlib import sha256
import json

from audit_versions_v333 import ROOT, GEN, CUTS, OUT, V, ARM
from audit_local_v333 import EDITS, actions

DEST = ROOT / "artifacts/local-v333r2/outcomes"
OLD = ROOT / "runs/local-v331/generation/Q-D"
READ = {"read_file", "search_file", "search_repository", "locate_work", "list_files"}
TEST = {"run_tests", "run_patch_review_tests"}


def read(path):
    return json.loads(path.read_bytes())


def dump(name, obj):
    (DEST / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def table(name, rows):
    with (DEST / name).open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(
            f, lineterminator="\n", fieldnames=list(dict.fromkeys(k for row in rows for k in row))
        )
        w.writeheader()
        w.writerows(rows)


def grade(root, task):
    folder = root / "scores" / V / ARM / task
    (report,) = folder.rglob("report.json")
    obj = read(report)[task]
    assert obj["patch_successfully_applied"] is True and not obj["infra_failure"]
    assert obj["resolved"] is read(folder / "score.json")["resolved"]
    out = dict(resolved=obj["resolved"], report_sha256=sha256(report.read_bytes()).hexdigest())
    for name, group in obj["tests_status"].items():
        if name not in ("FAIL_TO_PASS", "PASS_TO_PASS"):
            continue
        out[name] = dict(
            passed=len(group["success"]),
            failed=len(group["failure"]),
            examples=group["failure"][:4],
        )
    out["removed"] = "removed successfully" in report.with_name("run_instance.log").read_text(
        errors="replace"
    )
    return out


def step_info(e):
    a = e.get("decision") or {}
    resp = e.get("response") or {}
    return (
        a.get("action") or e["status"],
        a.get("arguments") or {},
        resp.get("ok"),
        resp.get("result") or {},
        resp.get("error") or {},
    )


def key(ref):
    return ref["object_id"] + "/" + ref["version_id"] if ref else ""


ADMIN = {
    "organization_protocol",
    "organization_decision",
    "organization_choice",
    "dynamic_contract",
    "fixed_organization",
    "dynamic_organization",
    "actor_delivery_checklist",
}


def history_counts(wire, ctr):
    exposed = False
    for msg in wire["messages"][:-1]:
        body = msg.get("content") or ""
        if msg["role"] != "user" or not isinstance(body, str) or not body.startswith("{"):
            continue
        try:
            o = json.loads(body)
        except json.JSONDecodeError:
            continue
        if not isinstance(o, dict):
            continue
        for kind, data in (
            ("snapshot", o.get("observation")),
            ("delta", (o.get("observation_delta") or {}).get("changed")),
        ):
            if not isinstance(data, dict):
                continue
            ctr["history_" + kind] += 1
            if ADMIN.intersection(data):
                ctr["legacy_" + kind] += 1
                exposed = True
    ctr["requests_with_legacy"] += exposed
    ctr["tool_slots"] += len(wire["tools"])


def scan(d, which, details, decisions, tests):
    task = d.name
    ep = d / "episode"
    events = read(ep / "boundary.json")["outcomes"]
    all_calls = read(d / "local-calls.json")
    workers = [c for c in all_calls if c["role"] == "worker"]
    opening = read(d / "opening.json")
    assert opening == read(OLD / task / "opening.json")
    status = read(d / "generation-status.json")
    assert status["logical_tokens"] == sum(c["total_tokens"] for c in all_calls) + opening["tokens"]
    observed = [
        (i, e)
        for i, e in enumerate(events, 1)
        if e["status"] not in {"team_budget_exhausted", "model_budget_exhausted"}
    ]
    assert len(observed) == len(workers)
    end = read(d / "endpoints.json")
    assert sha256((d / "locked.patch").read_bytes()).hexdigest() == end["code"]["patch"]
    final = end["code"]["source_reference"]
    ctr = Counter(opening=opening["tokens"], total=status["logical_tokens"], calls=len(all_calls))
    for c in all_calls:
        for k in ("input_tokens", "output_tokens", "total_tokens"):
            ctr[c["role"] + "_" + k] += c[k]
        ctr[c["role"] + "_calls"] += 1
        ctr[c["role"] + "_length"] += int(c["finish_reason"] == "length")
    seen = set()
    traces = []
    checks = []
    by_role = {}
    edit_steps = []
    entries = []
    for (n, row), c in zip(observed, workers, strict=True):
        m = row["worker_id"]
        assert m == c["member"]
        name, k, ok, v, err = step_info(row)
        q = ep / "api" / c["request"]
        wire = read(q / "http_request.raw")
        history_counts(wire, ctr)
        u = json.loads(wire["messages"][-1]["content"])
        ctx = u["decision_context"]
        org = u["organization_context"]
        signer = m == org["final_signer"]
        names = {x["function"]["name"] for x in wire["tools"]}
        editable = "replace_file" in names
        assignment = org["assignments"]
        duties = sorted({r for x in assignment for r in x["member_assignment"]["duties"]})
        budget = ctx.get("budget") or {}
        current = ctx["workspace"].get("version", {})
        ref = v.get("source_reference") or {}
        rc = (err.get("rejection") or {}).get("code")
        invalid = ""
        if name == "model_format_feedback":
            fn = read(q / "http_response.raw")["choices"][0]["message"].get("tool_calls") or []
            invalid = ",".join(x["function"]["name"] for x in fn)
        ct = by_role.setdefault(m, Counter())
        ct["calls"] += 1
        ct["tokens"] += c["total_tokens"]
        tags = dict(
            lookup=name in READ,
            read_file=name == "read_file",
            edits=name in EDITS and ok,
            messages=name == "send_message" and ok,
            unpublished_visible=signer
            and any(
                x["state"] == "unpublished"
                for x in (ctx.get("handoff_status") or {}).get("members", [])
            ),
            reports=name == "request_organization" and ok,
            format_error=name == "model_format_feedback",
            message_to_signer=name == "send_message"
            and ok
            and k.get("recipient") == org["final_signer"],
            refused=bool(err),
            editable=editable,
            signer=signer,
            signer_no_edit=signer and not editable,
            signer_conflict=signer and ctx.get("conflicts"),
            signer_conflict_no_edit=signer and ctx.get("conflicts") and not editable,
            signer_empty=signer and not ctx["workspace"]["changed_count"],
            signing_window=signer and budget.get("submission_decision"),
            attempts=name in TEST,
            test_rejected=name in TEST and not ok,
            test_executed=name in TEST and v.get("executed"),
            publications=name == "fix_patch" and ok,
            merges=name == "integrate_patch" and ok,
            conflicts=name == "integrate_patch" and ok and v.get("conflict_count"),
            confirmed=name in ("complete_work", "complete_evidence") and ok,
            submit_selected=name == "submit_integration",
            signed=name == "submit_integration" and ok,
            locate_ok=name == "locate_work" and ok,
        )
        path = k.get("path") or ""
        if tags["edits"]:
            edit_steps.append(n)
        repeat = False
        if name == "read_file" and ok:
            identity = (m, key(ref) or key(current), json.dumps(k, sort_keys=True))
            repeat = identity in seen
            seen.add(identity)
        tags["same_read_args"] = repeat
        for tag, value in tags.items():
            if value:
                ctr[tag] += 1
                ct[tag] += 1
        if tags["lookup"]:
            ctr["lookup_turn_tokens"] += c["total_tokens"]
        if repeat:
            ctr["same_read_turn_tokens"] += c["total_tokens"]
        if tags["signer_conflict_no_edit"]:
            ctr["conflict_no_edit_turn_tokens"] += c["total_tokens"]
        if tags["signer_no_edit"]:
            ctr["signer_no_edit_turn_tokens"] += c["total_tokens"]
        if tags["test_executed"]:
            num = (v.get("counts") or {}).get("tests_run") or 0
            counted = num > 0
            passed = bool(v.get("passed")) and counted
            on_final = key(ref) == key(final)
            ctr["counted"] += counted
            ctr["pass"] += passed
            ctr["final_counted"] += on_final and counted
            ctr["final_pass"] += on_final and passed
            checks.append(
                dict(
                    task=task,
                    step=n,
                    member=m,
                    source=key(ref),
                    sha=v.get("files_sha256"),
                    selection=json.dumps(k.get("selection"), sort_keys=True),
                    status=v.get("validation_status"),
                    cases=num,
                    passed=passed,
                    on_final=on_final,
                    report=v.get("report_id"),
                )
            )
        entry = dict(
            task=task,
            step=n,
            member=m,
            action=name,
            format_tool=invalid,
            accepted=ok,
            refusal=rc or err.get("type"),
            file=path,
            patch=k.get("patch_id") or v.get("patch_id"),
            source=key(ref),
            tree=v.get("files_sha256"),
            version_before=key(current),
            graph=org["organization_version"],
            duties=",".join(duties),
            can_edit=editable,
            can_publish="fix_patch" in names,
            can_sign="submit_integration" in names,
            signing_window=bool(tags["signing_window"]),
            budget_before=budget.get("team_before_current_request"),
            conflict=bool(ctx.get("conflicts")),
            sees_unpublished=bool(tags["unpublished_visible"]),
            exact_repeat=repeat,
            test_link=(v.get("receipt_binding") or {}).get("mode"),
            linked_sequences="|".join(
                str(t)
                for t in sorted(
                    {z["test_sequence"] for z in (v.get("receipt_binding") or {}).get("checks", [])}
                )
            ),
            changed_paths="|".join(v.get("paths") or []) if tags["edits"] or tags["merges"] else "",
            attempted_scope="|".join((k.get("file_scope") or {}).get("paths", []))
            if name == "request_organization"
            else "",
            merge_conflicts=json.dumps(v.get("conflicts", [])) if tags["merges"] else "",
            risk_count=(ctx.get("regression_review") or {}).get("total_risks"),
            own_checks=(ctx.get("before_submission") or {}).get("own_counted_runs"),
            requirement_states=json.dumps(
                (ctx.get("before_submission") or {}).get("requirement_evidence")
            ),
            conflicts_visible=json.dumps(ctx.get("conflicts", [])),
            edit_exception=json.dumps(
                (ctx.get("file_authority") or {}).get("signer_conflicts", [])
            ),
            cursor_text_none=k.get("cursor") == "None",
            message_to=k.get("recipient") if name == "send_message" else None,
            next_choice=ctx.get("next_choice", "") if signer or "fix_patch" in names else "",
            token=c["total_tokens"],
            request=c["request"],
        )
        entries.append(entry)
        if signer:
            traces.append(entry)
    ctr["distinct_checks"] = len({(x["sha"], x["selection"]) for x in checks if x["sha"]})
    ctr["distinct_counted"] = len(
        {(x["sha"], x["selection"]) for x in checks if x["sha"] and x["cases"]}
    )
    ctr["turns_before_first_edit"] = edit_steps[0] - 1 if edit_steps else len(workers)
    ctr["pre_edit_worker_tokens"] = sum(
        x["token"] for x in entries[: ctr["turns_before_first_edit"]]
    )
    osa_calls = [c for c in all_calls if c["role"] == "osa"]
    offset = 0
    declist = read(ep / "result.json")["decisions"]
    for x in declist:
        n = x["opportunity"]
        ops = x.get("completed") or []
        ctr["osa_" + x["status"]] += 1
        turn = next((op["member"] for op in ops if op["operation"] == "TURN"), None)
        match = bool(turn and any(e["step"] == n + 1 and e["member"] == turn for e in entries))
        ctr["turn_next"] += match
        for o in ops:
            ctr["op_" + o["operation"]] += 1
        if x["status"] == "CHANGE":
            ctr["changes_after_first_edit"] += bool(edit_steps and n >= edit_steps[0])
        target = next(iter(x.get("verification_targets") or []), {})
        follow = []
        if target:
            ctr["verify_v1"] += target["target"].endswith("/v1")
            follow = [
                t["step"]
                for t in checks
                if t["member"] == target["reviewer"]
                and t["step"] > n
                and t["cases"]
                and (
                    t["source"] == target["target"]
                    or t["source"] == target.get("own_source")
                    and target["route"] == "same_tree"
                )
            ]
            ctr["verify_follow"] += bool(follow)
        if which == "333":
            p = ep / "decisions" / f"{n:04d}"
            proposal = read(p / "proposal.json") if (p / "proposal.json").exists() else {}
            gap = (proposal.get("assessment") or {}).get("event")
            inputs = {}
            if x["status"] != "NOT_EVALUATED":
                phases = read(p / "phase-usage.json")
                c = osa_calls[offset]
                offset += len(phases)
                body = json.loads(
                    read(ep / "osa-api" / c["request"] / "http_request.raw")["messages"][-1][
                        "content"
                    ]
                )
                assert body["project"]["trigger"]["step"] == n
                ds = body["decision_state"]
                ops_offered = [op for v in body["choices"].values() for op in v["operations"]]
                inputs = dict(
                    request=c["request"],
                    phases=len(phases),
                    choices=len(body["choices"]),
                    offered_types="|".join(sorted({op["operation"] for op in ops_offered})),
                    conflicts_in_project="conflict" in str(body["project"]).lower(),
                    has_known_regression=bool(ds["project_state"]["known_regressions"]),
                    unpublished="unpublished" in str(body["handoff_status"]),
                    msg_count=len(ds["independent_evidence"]["findings"]),
                    triggers="|".join(ds["project_state"]["trigger"]),
                )
            decisions.append(
                dict(
                    task=task,
                    step=n,
                    status=x["status"],
                    gap=gap,
                    operations=json.dumps(ops, separators=(",", ":")),
                    priority=turn,
                    acted_next=match if turn else None,
                    reviewer=target.get("reviewer"),
                    target=target.get("target"),
                    check_steps=follow,
                    **inputs,
                )
            )
    if which == "333":
        assert offset == len(osa_calls)
        details.extend(entries)
        tests.extend(checks)
    return dict(
        task=task,
        code=end["code"]["resolved"],
        delivery=end["delivery"]["resolved"],
        empty=end["code"].get("empty"),
        termination=status["termination"],
        counts=ctr,
        members=by_role,
        final=key(final),
        first_edit=edit_steps[:1],
        last_signer=traces[-1],
        actions=actions(events),
    )


def main():
    DEST.mkdir(exist_ok=True, parents=True)
    details, decisions, tests = [], [], []
    summary = {}
    for which, root in [("333", GEN), ("331", OLD)]:
        rows = [
            scan(root / d.name, which, details, decisions, tests)
            for d in sorted(GEN.iterdir())
            if d.is_dir()
        ]
        totals = sum((x["counts"] for x in rows), Counter())
        summary[which] = dict(rows=rows, totals=totals)
        print(which, totals["worker_calls"], totals["total"])
    dump("comparison.json", summary)
    table("actions.csv", details)
    table("decisions.csv", decisions)
    table("tests.csv", tests)
    grades = {}
    for x in summary["333"]["rows"]:
        t = x["task"]
        grades[t] = dict(final=grade(GEN.parents[2], t) if not x["empty"] else "empty_candidate")
        if t in CUTS:
            grades[t]["intermediate"] = dict(
                **read(OUT / "generation" / V / ARM / t / "receipt.json"), **grade(OUT, t)
            )
    dump("grades.json", grades)
    orig = read(GEN.parents[2] / "paired-v331.json")
    assert {r["task"] for r in orig["rows"]} == set(grades) and all(
        r["selected"] == "recovery" for r in orig["rows"]
    )
    dump(
        "accounting.json",
        dict(
            inference=orig["inference_tokens"],
            combined=orig["combined_inference_tokens"],
            original_interruptions=[
                read(GEN.parents[2] / "admitted" / (r["task"] + ".json"))["original"]
                for r in orig["rows"]
            ],
        ),
    )
    for row in summary["333"]["rows"]:
        t = row["task"]
        if not row["empty"]:
            assert row["code"] == grades[t]["final"]["resolved"]
        else:
            assert row["code"] is False
        if t in CUTS:
            ref = grades[t]["intermediate"]
            assert (
                next(k for k in details if k["task"] == t and k["step"] == ref["step"])["tree"]
                == ref["files_sha256"]
            )


if __name__ == "__main__":
    main()
