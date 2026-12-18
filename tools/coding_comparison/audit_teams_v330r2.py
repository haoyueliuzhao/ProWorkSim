"""Offline audit of v330r2. Keep official outcomes and diagnostic checks separate."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/local-v330r2"
RUN = ROOT / "runs/local-v330r2"
GEN = RUN / "generation"
DIAG = ROOT / "runs/audit-v330r2-product-only"
SIGN = "member_001"
CHANGES = {"replace_file", "write_file", "delete_file", "rename_file", "create_file"}
TESTS = {"run_tests", "run_patch_review_tests"}


def read(p):
    return json.loads(p.read_bytes())


def summary(path, task):
    files = list(path.rglob("report.json"))
    if not files:
        return {}
    assert len(files) == 1
    report = read(files[0])[task]
    return {
        name: dict(
            passed=len(row["success"]), failed=len(row["failure"]), examples=row["failure"][:3]
        )
        for name, row in report.get("tests_status", {}).items()
        if name in ("FAIL_TO_PASS", "PASS_TO_PASS")
    }


def control(arm, t):
    prefix = Path("osa-local-v330r2") / arm / t
    p = DIAG / "scores" / prefix
    raw = read(DIAG / "generation" / prefix / "prediction.json")["model_patch"]
    return dict(
        task=t,
        group=arm,
        sha256=sha256(raw.encode()).hexdigest(),
        result=read(p / "score.json"),
        tests=summary(p, t),
    )


def check_osa(ep, events, calls):
    history = {}
    for rec in map(json.loads, (ep / "graph-history.jsonl").read_text().splitlines()):
        if rec["reason"] in ("worker", "OSA"):
            history[rec["opportunity"], rec["reason"]] = read(
                ep / "graph-objects" / (rec["refs"]["organization"] + ".json")
            )["data"]
    results = []
    counters = Counter()
    owners = defaultdict(list)
    turns = []
    actions = Counter()
    dimensions = Counter()
    errors = Counter()
    triggers = Counter()
    causes = Counter()
    idx = 0
    last_change = None
    for path in sorted((ep / "decisions").glob("*/decision.json")):
        d = read(path)
        k = d["opportunity"]
        status = d["status"]
        counters[status] += 1
        trace = (
            read(path.with_name("assessment.json"))
            if path.with_name("assessment.json").exists()
            else []
        )
        phases = [x for x in trace if x.get("phase") in ("organization", "organization_repair")]
        used = calls[idx : idx + len(phases)]
        idx += len(phases)
        tokens = sum(x["total_tokens"] for x in used)
        assert tokens == d.get("tokens", 0)
        counters[status + "_tokens"] += tokens
        limited = [x["finish_reason"] == "length" and x["reasoning_only"] for x in used]
        counters["length_only"] += sum(limited)
        counters["length_only_tokens"] += sum(
            c["total_tokens"] for c, hit in zip(used, limited) if hit
        )
        counters["length_only_seconds"] += sum(c["seconds"] for c, hit in zip(used, limited) if hit)
        if status == "INVALID":
            counters["invalid_truncated_" + str(sum(limited))] += 1
        if len(phases) == 2:
            counters["repaired_attempts"] += 1
            counters["repair_successes"] += status != "INVALID"
        errors.update(tr["error"] for tr in phases if tr.get("error"))
        row = dict(
            step=k,
            status=status,
            tokens=tokens,
            requests=[
                dict(error=tr.get("error"), limit_only=hit, request=c["request"])
                for tr, hit, c in zip(phases, limited, used, strict=True)
            ],
        )
        results.append(row)
        if status != "CHANGE":
            continue
        state = read(path.with_name("state.json"))
        gaps = state["project_graph"]["trigger"]["possible_gaps"]
        triggers.update(set(gaps))
        row["trigger"] = gaps
        row["gap"] = phases[-1]["reply"]["gap"]
        causes[row["gap"]] += 1
        a, b = history[k, "worker"], history[k, "OSA"]
        assert (
            a["version"] == d["version_before"]
            and b["version"] == d["version_after"]
            and b["version"] > a["version"]
        )
        fields = [f for f in a if f != "version" and a[f] != b[f]]
        row["changed_fields"] = fields
        counters["only_schedule"] += fields == ["priority"]
        if last_change is not None:
            counters["within_three"] += k - last_change <= 3
            counters["consecutive"] += k - last_change == 1
        last_change = k
        row["ops"] = d["completed"]
        for op in d["completed"]:
            m, t = op.get("member"), op.get("task")
            name = op["operation"]
            actions[name] += 1
            dimensions[op["dimension"]] += 1
            if name == "TURN":
                turns.append((k, m))
            if name == "OWNER":
                owners[t].append((k, m))
            if name in ("INTEGRATE", "ROLE") and a["roles"].get(f"{t}/{m}/{name}") == [
                t,
                m,
                op["role"],
            ]:
                counters["same_" + name] += 1
    assert idx == len(calls)
    spans = []
    for tid, seq in owners.items():
        for j, ((start, member), (stop, new)) in enumerate(zip(seq, seq[1:])):
            between = [x for x in events[start:stop] if x["worker_id"] == member]
            moves = [
                x
                for x in between
                if (x.get("response") or {}).get("ok")
                and (x.get("decision") or {}).get("action")
                in CHANGES | TESTS | {"fix_patch", "integrate_patch"}
            ]
            spans.append(
                dict(
                    package=tid,
                    start=start,
                    stop=stop,
                    member=member,
                    successor=new,
                    actions=len(between),
                    edits_checks_or_patch=len(moves),
                )
            )
            counters["owner_intervals"] += 1
            counters["owner_no_turn"] += not between
            counters["owner_no_edit_test_patch"] += not moves
            counters["owner_return"] += j > 0 and seq[j - 1][1] == new and new != member
    for k, m in turns:
        following = events[k:]
        counters["turn_next"] += bool(following and following[0]["worker_id"] == m)
        counters["turn_never"] += not any(s["worker_id"] == m for s in following)
    return dict(
        counts=counters,
        operations=actions,
        dimensions=dimensions,
        errors=errors,
        causes=causes,
        triggers=triggers,
        owner_intervals=spans,
        decisions=results,
    )


def tools(ep, g, t, events, workers, tree):
    counts = Counter()
    errors = Counter()
    cases = []
    scope = []
    last_step = []
    success = []
    publications = set()
    failures = defaultdict(list)
    if g == "S":
        for c in workers:
            m = read(ep / "api" / c["request"] / "http_response.raw")["choices"][0]["message"]
            for call in m.get("tool_calls") or []:
                counts[call["function"]["name"]] += 1
        return dict(native_calls=counts)
    assert [e["worker_id"] for e in events] == [x["member"] for x in workers]
    followups = []
    for n, (s, c) in enumerate(zip(events, workers, strict=True), 1):
        m = s["worker_id"]
        d = s.get("decision") or {}
        name = d.get("action")
        args = d.get("arguments") or {}
        resp = s.get("response") or {}
        result = resp.get("result") or {}
        err = resp.get("error") or {}
        reason = (err.get("rejection") or {}).get("code") or err.get("code")
        if err:
            errors[name + "/" + str(reason)] += 1
        if name in TESTS:
            counts["test_attempts"] += 1
            if reason == "public_test_selection_invalid":
                ctx = err["rejection"]["context"].get("public_entry") or {}
                counts["invalid_targets"] += 1
                suggestions = ctx.get("suggestions") or []
                counts["with_suggestions"] += bool(suggestions)
                if suggestions:
                    later = [i for i in range(n, len(events)) if events[i]["worker_id"] == m]
                    detail = dict(step=n, member=m, next_turn=None, retry=None)
                    followups.append(detail)
                    if later:
                        i = later[0]
                        request = (
                            ep / "api" / workers[i]["request"] / "http_request.raw"
                        ).read_text()
                        visible = (
                            "suggestions" in request and suggestions[0]["targets"][0] in request
                        )
                        detail.update(next_turn=i + 1, suggestion_marker=visible)
                        counts["suggestion_marker"] += visible
                    for i in later:
                        action = events[i].get("decision") or {}
                        if action.get("action") != "run_tests":
                            continue
                        same = (action.get("arguments") or {}).get("selection") in suggestions
                        accepted = bool((events[i].get("response") or {}).get("ok"))
                        detail.update(retry=i + 1, exact_selection=same, accepted=accepted)
                        counts.update(dict(retry=1, exact_selection=same, accepted_retry=accepted))
                        break
            if v := result.get("versioned_test"):
                final = v["tree_hash"] == tree
                cases.append(
                    dict(
                        step=n,
                        member=m,
                        sequence=v["test_sequence"],
                        cases=v["executed_case_count"],
                        execution=v["execution_status"],
                        state=v["diagnostic"]["state"],
                        final_content=final,
                    )
                )
        if name == "integrate_patch" and reason == "structural_merge_conflict":
            failures[args["patch_id"]].append(n)
        if resp.get("ok") and name == "fix_patch":
            key = (result["files_sha256"], result["entry_metadata_sha256"])
            counts["published"] += 1
            counts["repeated_tree"] += key in publications
            publications.add(key)
        if resp.get("ok") and name == "integrate_patch":
            counts["merges"] += 1
            counts["signer_merges"] += m == SIGN
            counts["empty_merges"] += result.get("path_count") == 0
            counts["merge_conflicts"] += bool(result.get("conflict_count"))
            success.append(
                dict(
                    step=n,
                    member=m,
                    patch=result["patch_id"],
                    changed=result.get("path_count"),
                    conflicts=result.get("conflict_count"),
                )
            )
        if resp.get("ok") and name in CHANGES:
            path = args.get("path", "")
            if (
                path.startswith(("django/", "sphinx/", "sklearn/", "xarray/", "sympy/"))
                and "/tests/" not in path
            ):
                w = read(ep / "api" / c["request"] / "http_request.raw")
                b = json.loads(w["messages"][-1]["content"])
                org = b["organization_context"]
                assert org["member"] == m
                duties = sorted(
                    {d for job in org["assignments"] for d in job["member_assignment"]["duties"]}
                )
                scope.append(
                    dict(
                        step=n,
                        member=m,
                        path=path,
                        duties=duties,
                        edit_scope=b["decision_context"]["edit_scope"],
                    )
                )
                counts["source_writes"] += 1
                counts["no_implement_label"] += "implement" not in duties
        if m == SIGN:
            last_step.append(
                dict(
                    step=n,
                    tool=name,
                    status=s["status"],
                    tokens=c["total_tokens"],
                    request=c["request"],
                )
            )
    valid = [x for x in cases if x["final_content"] and (x["cases"] or 0) > 0]
    counts.update(
        dict(
            receipts=len(cases),
            zero_cases=sum(x["execution"] == "ZERO_CASES" for x in cases),
            final_counted=bool(valid),
            final_green=any(x["execution"] == "PASSED" for x in valid),
            signer_merged=bool(counts["signer_merges"]),
            conflicted=bool(counts["merge_conflicts"]),
        )
    )
    for entry in last_step[-2:]:
        w = read(ep / "api" / entry["request"] / "http_request.raw")
        b = json.loads(w["messages"][-1]["content"])["decision_context"]
        entry.update(
            budget=b["budget"],
            submission_offered=any(
                v["function"]["name"] == "submit_integration" for v in w["tools"]
            ),
        )
    return dict(
        counts=counts,
        errors=errors,
        followups=followups,
        tests=cases,
        source_writes=scope,
        merges=success,
        conflict_rejections=failures,
        last_signer=last_step[-3:],
    )


def main():
    source = read(RUN / "paired-audit.json")
    plan = read(ART / "protocol.json")
    rows = []
    groups = {}
    osa = defaultdict(Counter)
    for group in plan["routes"]:
        g = group[-1]
        total = Counter()
        tool_errors = Counter()
        roles = defaultdict(Counter)
        for t in plan["pilot"]:
            d = GEN / group / t
            ep = d / "episode"
            st = read(d / "generation-status.json")
            assert st["status"] == "closed"
            end = read(d / "endpoints.json")
            pred = read(d / "prediction.json")["model_patch"]
            assert end["code"]["patch"] == sha256(pred.encode()).hexdigest()
            score = RUN / "scores" / group / t
            assert (
                read(score / "score.json")["resolved"] == end["code"]["resolved"]
                if (score / "score.json").exists()
                else end["code"]["empty"]
            )
            tests = summary(score, t)
            files = re.findall("^diff --git a/(.*?) b/", pred, re.M)
            script = next(score.rglob("eval.sh"), None)
            overlap = [f for f in files if script and f in script.read_text()]
            r = next(x for x in source["rows"] if x["task"] == t and x["group"] == group)
            total.update(
                dict(
                    code=r["code"] is True,
                    unknown=r["code"] is None,
                    submitted=st["termination"] == "terminal_DELIVERED",
                    correct=r["delivery"] is True,
                    budget="budget" in st["termination"],
                    tokens=st["logical_tokens"],
                    closed=1,
                )
            )
            assert st["logical_tokens"] == r["usage"]["tokens"]
            for role, u in r["by_role"].items():
                roles[role].update({k: v for k, v in u.items() if v is not None})
            calls = read(d / "local-calls.json")
            events = (
                []
                if g == "S"
                else [
                    x
                    for x in read(ep / "boundary.json")["outcomes"]
                    if x["status"] not in ("team_budget_exhausted", "model_budget_exhausted")
                ]
            )
            analysis = tools(
                ep, g, t, events, [c for c in calls if c["role"] == "worker"], end["code"]["tree"]
            )
            total.update(analysis.get("counts", {}))
            tool_errors.update(analysis.get("errors", {}))
            if g == "D":
                assert read(d / "opening.json") == read(GEN / "Q-I" / t / "opening.json")
                assert (
                    read(ep / "opening-contract.json")["receipt"]["operations"]
                    == read(GEN / "Q-I" / t / "episode/opening-contract.json")["receipt"][
                        "operations"
                    ]
                )
                fourth = [c for c in calls if c.get("member") == "member_004"]
                analysis["fourth_member"] = dict(
                    calls=Counter(c["role"] for c in fourth),
                    tokens=sum(c["total_tokens"] for c in fourth),
                )
                results = check_osa(ep, events, [c for c in calls if c["role"] == "osa"])
                for name in ("counts", "operations", "dimensions", "errors", "causes", "triggers"):
                    osa[name].update(results[name])
                analysis["osa"] = results
            rows.append(
                dict(
                    task=t,
                    group=g,
                    code=r["code"],
                    delivery=r["delivery"],
                    termination=st["termination"],
                    logical_tokens=st["logical_tokens"],
                    patch=end["code"]["patch"],
                    paths=files,
                    eval_overlap=overlap,
                    tests=tests,
                    behavior=analysis,
                )
            )
        groups[g] = dict(totals=total, tool_errors=tool_errors, roles=roles)
    output = dict(
        groups=groups,
        osa=osa,
        raw_pairs=source["code_pairs"],
        project_pairs=source["project_delivery_pairs"],
        physical=source["physical"],
        diagnostics=[
            control("Q-S", "django__django-11141"),
            control("Q-I", "django__django-11179"),
            control("Q-D", "django__django-11179"),
        ],
        rows=rows,
    )
    (ART / "system-osa-audit.json").write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n"
    )
    for g in groups:
        print(g, groups[g]["totals"])
    print(dict(osa))


if __name__ == "__main__":
    main()
