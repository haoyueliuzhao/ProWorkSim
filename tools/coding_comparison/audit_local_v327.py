"""Read-only analysis of completed v327 runs. No model, container or score calls."""

import csv
import hashlib
import json
from collections import Counter
from statistics import mean
from observe_local_v327 import GEN, ART, WORK, read, ARMS
from audit_local_v321 import parse_call, product

DEST = ART / "comparison"
PUBLIC = {
    "fix_patch",
    "handoff_patch",
    "send_message",
    "run_tests",
    "run_patch_review_tests",
    "integrate_patch",
    "complete_evidence",
    "record_public_check",
    "adopt_evidence",
}


def csv_file(name, rows):
    with (DEST / name).open("w", encoding="utf-8", newline="") as out:
        wr = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        wr.writeheader()
        wr.writerows(rows)


def contains(value, body):
    """Decoded message text, not a prefix or a hash in the model input."""
    if isinstance(value, str):
        if body in value:
            return True
        if value.startswith(("{", "[")):
            try:
                return contains(json.loads(value), body)
            except ValueError:
                pass
    if isinstance(value, dict):
        value = list(value.values())
    return isinstance(value, list) and any(contains(x, body) for x in value)


def actions(base):
    ep = base / "episode"
    calls = [c for c in read(base / "local-calls.json") if c["role"] == "worker"]
    responses = [
        v
        for v in read(ep / "boundary.json")["outcomes"]
        if v["status"] not in ("team_budget_exhausted", "model_budget_exhausted")
    ]
    result = []
    for idx, (c, row) in enumerate(zip(calls, responses, strict=True), 1):
        where = ep / "api" / c["request"]
        wire = read(where / "http_request.raw")
        body = json.loads(wire["messages"][-1]["content"])
        org = body["organization_context"]
        assert row["worker_id"] == org["member"] == c["member"]
        for prev in result:
            if prev["receiver"] == c["member"] and prev["first_receiver_request"] is None:
                prev["first_receiver_request"] = idx
                text = prev["args"].get("body", "")
                prev["full_text_in_first"] = bool(text and contains(wire["messages"], text))
        tool, args = parse_call(read(where / "http_response.raw"))
        resp = row.get("response") or {}
        data = resp.get("result") or {}
        test = data.get("versioned_test") or {}
        source = test.get("source_reference") or {}
        result.append(
            dict(
                step=idx,
                actor=c["member"],
                graph=org["organization_version"],
                tool=tool or "unparsed",
                ok=resp.get("ok") is True,
                status=row["status"],
                data=data,
                args=args or {},
                receiver=args.get("recipient")
                if tool == "send_message" and data.get("message_sequence")
                else None,
                first_receiver_request=None,
                full_text_in_first=None,
                tokens=c["total_tokens"],
                diagnostics=[
                    t["sequence"]
                    for t in body["decision_context"]["verification_review"].get("diagnostics", [])
                ],
                reason=(resp.get("error") or {}).get("message", "").split("{")[0][:110]
                if tool in {"record_public_check", "run_tests"}
                else "",
                targets=org.get("verification_targets") or [],
                test_ref=source.get("object_id", "") + "/" + source.get("version_id", ""),
                public=resp.get("ok") is True
                and tool in PUBLIC
                and not data.get("channel_request"),
            )
        )
    return result


def decision_rows(base, acts, cuts):
    ep = base / "episode"
    all_records = read(ep / "result.json")["decisions"]
    physical = iter(c for c in read(base / "local-calls.json") if c["role"] == "osa")
    rows = []
    for dec in all_records:
        n = dec["opportunity"]
        folder = ep / "decisions" / f"{n:04}"
        st = read(folder / "state.json")
        tr = st["project_graph"]["trigger"]
        workload = tr["workload"]
        p = read(folder / "proposal.json", {})
        picked = st["candidates"].get(p.get("choice"), {})
        op = dec["completed"]
        who = picked.get("producer")
        active = dec["status"] == "CHANGE"
        changed = [
            z["opportunity"]
            for z in all_records
            if z["status"] == "CHANGE" and z["opportunity"] > n
        ]
        until = min(changed, default=len(acts))
        rest = [a for a in acts[n:] if a["actor"] == who] if active else []
        window = [a for a in rest if a["step"] <= until]
        tests = [
            a
            for a in rest
            if a["ok"]
            and a["tool"] in ("run_tests", "run_patch_review_tests")
            and a["data"].get("versioned_test")
        ]
        ass = read(folder / "assessment.json", [])
        offered = ass[0]["menu"]["available"]
        if active:
            assert p["choice"] in offered
        phases = read(folder / "phase-usage.json", [])
        reqs = [next(physical) for _ in phases]
        assert sum(c["total_tokens"] for c in reqs) == dec["tokens"]
        target = next(iter(dec.get("verification_targets", [])), {})
        matching = [a for a in tests if a["test_ref"] == target.get("own_source")]
        first = rest[0] if rest else None
        row = dict(
            task=base.name,
            step=n,
            status=dec["status"],
            source=dec.get("disposition_source"),
            gaps=" | ".join(tr["possible_gaps"]),
            blocked=bool(workload["blocked"]),
            pending=bool(workload["pending"]),
            options=len(st["candidates"]),
            offered_options=len(offered),
            available=" ".join(
                sorted(
                    {z["dimension"] for key in offered for z in st["candidates"][key]["operations"]}
                )
            ),
            generated=" ".join(
                sorted({z["dimension"] for c in st["candidates"].values() for z in c["operations"]})
            ),
            attempts=len(reqs),
            repair_tokens=sum(c["total_tokens"] for c in reqs[1:]),
            review_purpose=next(
                (
                    t.get("purpose")
                    for t in first["targets"]
                    if t.get("target") == target.get("target")
                    and t.get("task") == target.get("task")
                ),
                None,
            )
            if target and first
            else None,
            reason_only=sum(c["reasoning_only"] for c in reqs),
            tokens=dec["tokens"],
            errors=" | ".join(str(x["error"]) for x in ass if x.get("error")),
            choice=p.get("choice"),
            gap=(p.get("assessment") or {}).get("event"),
            before=dec["version_before"],
            after=dec["version_after"],
            operations=" ".join(z["operation"] for z in op),
            dimensions=" ".join(sorted(set(z["dimension"] for z in op))),
            producer=who,
            recipient=picked.get("consumer"),
            expected=picked.get("artifact"),
            first_step=first["step"] if first else None,
            first_tool=first["tool"] if first else None,
            first_on_new_graph=first["graph"] == dec["version_after"] if first else None,
            until=until if active else None,
            turns_before_next=len(window) if active else None,
            public_steps=" ".join(str(a["step"]) + "-" + a["tool"] for a in window if a["public"]),
            turns_to_end=len(rest) if active else None,
            target=target.get("target"),
            reviewer_source=target.get("own_source"),
            target_shown=any(
                t.get("target") == target["target"] and t.get("task") == target["task"]
                for t in first["targets"]
            )
            if target and first
            else None,
            reviewer_test_steps=" ".join(str(a["step"]) for a in tests) if target else "",
            on_assigned_source=" ".join(
                str(a["step"]) + "-" + a["data"]["public_diagnostic"]["state"] for a in matching
            ),
            snapshot=next((c["checkpoint"] for c in cuts if c["step"] == n), None),
        )
        rows.append(row)
    assert next(physical, None) is None
    for c in cuts:
        stage = ep / "natural-boundaries" / str(c["step"])
        plan = read(stage / "resume-state.json")
        man = read(stage / "checkpoint/manifest.json")
        stored = next(r for r in rows if r["step"] == c["step"])
        assert man["identity"] == stored["snapshot"] and stored["status"] == "CHANGE"
        assert (
            c["candidate"] == stored["choice"] == read(stage / "selected-proposal.json")["choice"]
            and c["candidate"] in plan["candidates"]
        )
        assert man["prefix_tokens"] + c["osa"] + c["opening"] + c["remaining"] == 5_000_000

    return rows


def main():
    DEST.mkdir(exist_ok=True)
    summary = read(GEN / "summary.json")
    rows = read(WORK / "outcomes.json")["rows"]
    cases = []
    decisions = []
    ledger = []
    cuts = []
    for rec in rows:
        task = rec["task"]
        arm = rec["arm"]
        base = GEN / ("Q-" + arm) / task
        ep = base / "episode"
        rep = next(
            x for x in summary["rows"] if x["task"] == task and x["group"] == base.parent.name
        )
        assert rec["logical_tokens"] == rep["usage"]["tokens"]
        ends = read(base / "endpoints.json")
        assert all(
            ends[k]["resolved"] == rec[k] and isinstance(rec[k], bool) for k in ("code", "delivery")
        )
        if arm == "D":
            assert read(ep / "opening-contract.json") == read(
                GEN / "Q-I" / task / "episode/opening-contract.json"
            )
        if arm in "ID":
            assert rec["opening_matches_shared"]
        a = actions(base)
        ds = decision_rows(base, a, rec["cuts"])
        assert not ds or arm == "D"
        decisions += ds
        for c in rec["cuts"]:
            cuts.append(dict(task=task, **c))
        detail = rec["evidence"]
        test = detail["checks"]
        pub = detail["publications"]
        proxy = detail["retained_edit_proxy"] or {}
        changes = [r["step"] for r in ds if r["status"] == "CHANGE"]
        passes = [x for x in test if x["state"] == "PASSED"]
        third = [x for x in a if x["actor"] == "member_003"]
        grading = read(next((WORK / "scores" / base.parent.name / task).rglob("report.json")))[
            task
        ]["tests_status"]
        for x in a:
            data = x["data"]
            diag = data.get("public_diagnostic") or {}
            receipt = data.get("versioned_test") or {}
            ledger.append(
                dict(
                    task=task,
                    arm=arm,
                    step=x["step"],
                    member=x["actor"],
                    version=x["graph"],
                    tool=x["tool"],
                    status=x["status"],
                    accepted=x["ok"],
                    tokens=x["tokens"],
                    path=x["args"].get("path"),
                    patch=data.get("patch_id") or x["args"].get("patch_id"),
                    tree_id=data.get("files_sha256"),
                    check=diag.get("state"),
                    cases=(diag.get("counts") or {}).get("tests_run"),
                    test_ref=x["test_ref"] if receipt else None,
                    semantic=receipt.get("semantic_status"),
                    claims=len(receipt.get("requirement_claims", [])) if receipt else None,
                    receipt_number=receipt.get("test_sequence"),
                    check_selected=x["args"].get("test_sequence")
                    if x["tool"] == "record_public_check"
                    else None,
                    recent_own_receipts=" ".join(map(str, x["diagnostics"]))
                    if x["tool"] == "record_public_check"
                    else None,
                    reason=x["reason"],
                    check_status=data.get("check_status")
                    if x["tool"] == "record_public_check"
                    else None,
                    receiver=x["receiver"],
                    first_receiver_request=x["first_receiver_request"],
                    full_text_in_first=x["full_text_in_first"],
                    binding=(data.get("receipt_binding") or {}).get("mode"),
                )
            )
        roles = rep["by_role"]
        raw = [x for x in a if x["tool"] in ["run_tests", "run_patch_review_tests"]]
        cases.append(
            dict(
                task=task,
                arm=arm,
                code=rec["code"],
                delivery=rec["delivery"],
                termination=read(base / "generation-status.json")["termination"],
                f2p_failed=len(grading["FAIL_TO_PASS"]["failure"]),
                p2p_failed=len(grading["PASS_TO_PASS"]["failure"]),
                opening=rec["opening"],
                applied_graph=hashlib.sha256(
                    json.dumps(
                        read(ep / "opening-contract.json")["receipt"]["after"], sort_keys=True
                    ).encode()
                ).hexdigest()
                if arm != "S"
                else None,
                members=rec["opening_size"],
                worker_calls=len(a),
                worker_input=roles["worker"]["input_tokens"],
                worker_output=roles["worker"]["output_tokens"],
                worker_tokens=roles["worker"]["tokens"],
                opening_tokens=rec["shared_charge"],
                osa_tokens=sum(k["tokens"] for k in ds),
                other_tokens=rec["logical_tokens"]
                - rec["shared_charge"]
                - sum(k["tokens"] for k in ds)
                - roles["worker"]["tokens"],
                tokens=rec["logical_tokens"],
                turns_003=len(third),
                tokens_003=sum(x["tokens"] for x in third),
                public_003=" ".join(x["tool"] for x in third if x["public"]),
                non_ok_responses=sum(not x["ok"] for x in a),
                test_attempts=len(raw),
                test_refused=sum(not x["ok"] for x in raw),
                test_receipts=len(test),
                test_pass=len(passes),
                pass_on_final=sum(x["same_tree"] for x in passes),
                claims_at_test=sum(len(x["claims"]) for x in test),
                record_requests=sum(x["tool"] == "record_public_check" for x in a),
                record_accepted=sum(x["tool"] == "record_public_check" and x["ok"] for x in a),
                messages=len(detail["messages"]),
                bound_messages=sum(bool(x["test_ids"]) for x in detail["messages"]),
                publications=len(pub),
                merged=sum(bool(x["signer_merge"]) for x in pub),
                retained_product_merges=sum(
                    any(
                        product(k) and y["same_at_submission"] and y["changed_from_baseline"]
                        for k, y in x["paths"].items()
                    )
                    for x in pub
                ),
                retained_step=proxy.get("step"),
                retained_seconds=proxy.get("seconds_to_model_response"),
                change_steps=" ".join(map(str, changes)),
                after_retained=sum(n >= proxy["step"] for n in changes) if proxy else None,
                patch=ends["code"]["patch"],
            )
        )
    assert len(cases) == 32
    csv_file("episodes.csv", cases)
    csv_file("actions.csv", ledger)
    csv_file("decisions.csv", decisions)
    groups = {}
    for arm in ARMS:
        c = [v for v in cases if v["arm"] == arm]
        sums = {
            k: sum(v[k] for v in c)
            for k in (
                "code",
                "delivery",
                "worker_calls",
                "worker_input",
                "worker_output",
                "worker_tokens",
                "opening_tokens",
                "osa_tokens",
                "other_tokens",
                "tokens",
                "turns_003",
                "tokens_003",
                "non_ok_responses",
                "test_attempts",
                "test_refused",
                "test_receipts",
                "test_pass",
                "pass_on_final",
                "claims_at_test",
                "record_requests",
                "record_accepted",
                "messages",
                "bound_messages",
                "publications",
                "merged",
                "retained_product_merges",
            )
        }
        groups[arm] = dict(
            **sums,
            mean_tokens=mean(v["tokens"] for v in c),
            tasks_with_test=sum(v["test_receipts"] > 0 for v in c),
            tasks_passing_on_final=sum(v["pass_on_final"] > 0 for v in c),
            test_states=dict(Counter(x["check"] for x in ledger if x["arm"] == arm and x["check"])),
        )
    assert (
        sum(v["tokens"] for v in groups.values()) - groups["D"]["opening_tokens"]
        == summary["physical"]["tokens"]
    )
    change = [r for r in decisions if r["status"] == "CHANGE"]
    turns = [r for r in change if "TURN" in r["operations"].split()]
    checks = [r for r in change if r["target"]]
    dynamic = dict(
        decisions=len(decisions),
        statuses=Counter(x["status"] for x in decisions),
        responses=sum(x["attempts"] for x in decisions),
        repair_tokens=sum(x["repair_tokens"] for x in decisions),
        reasoning_only=sum(x["reason_only"] for x in decisions),
        generated=Counter(k for x in decisions for k in x["generated"].split()),
        menus=Counter(k for x in decisions for k in x["available"].split()),
        activated=Counter(k for x in change for k in x["dimensions"].split()),
        reserved=len(turns),
        next_on_new_graph=sum(
            x["first_step"] == x["step"] + 1 and x["first_on_new_graph"] for x in turns
        ),
        turns_until_change_or_end=Counter(x["turns_before_next"] for x in turns),
        any_public_step_until_change_or_end=sum(bool(x["public_steps"]) for x in turns),
        verification=len(checks),
        target_shown=sum(x["target_shown"] for x in checks),
        assigned_source_test=sum(bool(x["on_assigned_source"]) for x in checks),
        decision_with_wait=sum(x["blocked"] or x["pending"] for x in decisions),
    )
    ans = dict(groups=groups, dynamic=dynamic, physical=summary["physical"], cuts=cuts)
    (DEST / "summary.json").write_text(json.dumps(ans, indent=2) + "\n")
    print(json.dumps(groups, indent=2))


if __name__ == "__main__":
    main()
