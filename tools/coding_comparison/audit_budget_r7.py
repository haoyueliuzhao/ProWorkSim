"""Read-only r7 budget and bottleneck analysis. Writes a compact, dated audit on stdout."""

from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/local-v333r5"
EDITS = {"write_file", "create_file", "replace_file", "delete_file", "rename_file"}
CHECKS = {"run_tests", "run_patch_review_tests"}
READS = {
    "list_files",
    "locate_work",
    "read_file",
    "search_file",
    "search_repository",
    "read_task",
    "read_test_result",
    "read_work_event",
    "work_history_read",
    "work_history_search",
    "diff_workspace",
}
COMM = {"request_organization", "send_message", "work_note", "dynamic_status"}
GROUPS = {"read": READS, "coordination": COMM, "test": CHECKS, "edit": EDITS}


def load(f):
    return json.loads(f.read_bytes())


def product(path):
    # Classify these eight repositories' shipped modules, excluding root reproductions and fixtures.
    return (
        path.startswith(("xarray/", "django/", "sklearn/", "sphinx/", "sympy/"))
        and not set(Path(path).parts[:-1]) & {"tests", "test"}
        and not Path(path).name.startswith("test_")
    )


def history(ep):
    ids = {}
    acts = {}
    replies = {}
    orders = defaultdict(list)
    fmt = set()
    ordinal = 0
    kinds = {
        k.encode()
        for k in (
            "organization_opportunity_consumed",
            "model_response",
            "policy_decision",
            "model_tool_result",
            "model_format_feedback",
            "repair_assigned_r7",
            "repair_progress_r7",
        )
    }
    with (ep / "runtime/experience.jsonl").open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                break
            if line[:160].split(b'"kind": "', 1)[-1].split(b'"')[0] not in kinds:
                continue
            e = json.loads(line)
            p = e["payload"]
            k = e["kind"]
            if k == "organization_opportunity_consumed":
                ordinal += 1
            elif k == "model_response" and (p["opportunity_id"] or "").startswith(
                "staff-opportunity-"
            ):
                ids[p["service_completion_id"]] = p["call_id"]
            elif k == "model_format_feedback":
                fmt.add(p["call_id"])
            elif k == "policy_decision":
                a = p["decision"]
                acts[a.get("model_call_id")] = a
            elif k == "model_tool_result":
                replies[p["call_id"]] = p.get("world_response") or {}
            elif k.startswith("repair_"):
                orders[p["id"]].append(dict(p, step=ordinal))
    return ids, acts, replies, orders, fmt


def audit(base):
    ep = base / "episode"
    end = load(base / "endpoints.json") if (base / "endpoints.json").exists() else {}
    status = (
        load(base / "generation-status.json") if (base / "generation-status.json").exists() else {}
    )
    calls = load(base / "local-calls.json")
    ids, acts, replies, orders, fmt = history(ep)
    inherited = load(base / "opening.json")["tokens"]
    total = inherited
    groups = Counter(opening=inherited)
    output = 0
    reject = Counter()
    seq = []
    mem = Counter()
    tests = {}
    reads = {}
    now = Counter()
    changes = Counter()
    for j, c in enumerate(calls):
        role = c["role"]
        charge = c["total_tokens"]
        total += charge
        output += c["output_tokens"]
        if role != "worker":
            groups[role] += charge
            continue
        cid = ids.get(c["provider_response_id"])
        a = acts.get(cid, {})
        tool = a.get("action") or ("format" if cid in fmt else "other")
        args = a.get("arguments") or {}
        resp = replies.get(cid, {})
        result = resp.get("result") or {}
        err = ((resp.get("error") or {}).get("rejection") or {}).get("code")
        path = args.get("path", "")
        step = len(seq) + 1
        actor = c["member"][-1]
        mem[actor] += charge
        category = next((g for g, names in GROUPS.items() if tool in names), "other")
        if err or tool == "format":
            reject[err or tool] += 1
            category = "rejected"
        groups[category] += charge

        v = (result.get("source_reference") or {}).get("version_id")
        row = dict(
            n=step,
            actor=actor,
            tool=tool,
            charge=charge,
            total=total,
            category=category,
            ok=resp.get("ok"),
        )
        if j + 1 < len(calls):
            row["next_request_gap_s"] = round(calls[j + 1]["started"] - c["finished"], 2)
        if err:
            row["error"] = err
        if tool == "integrate_patch":
            row["structure_supplied"] = "structure" in args
            if err == "stale_structure_selection":
                row["conflicts"] = len(resp["error"]["rejection"]["context"]["conflicts"])
        if result.get("files_sha256"):
            row["files"] = result["files_sha256"][:12]
        if v:
            row["v"] = v
        if path:
            row["path"] = path
        if tool in EDITS and resp.get("ok"):
            row["product"] = product(path)
        if tool in ("fix_patch", "integrate_patch", "open_patch_review"):
            row["patch"] = args.get("patch_id") or result.get("patch_id")
            if result.get("paths"):
                row["paths"] = result["paths"]
        if tool == "read_file" and resp.get("ok"):
            key = (
                path,
                result.get("start_character"),
                result.get("end_character"),
                result.get("text_sha256"),
            )
            if all(x is not None for x in key):
                if key in reads:
                    row["repeat_read"] = reads[key]
                reads.setdefault(key, step)
            if not result.get("text"):
                row["empty"] = True
        if tool in CHECKS and resp.get("ok"):
            t = result.get("versioned_test") or {}
            row.update(
                files=(t.get("files_sha256") or "")[:12],
                diagnostic=(t.get("diagnostic") or {}).get("state"),
                tests=t.get("executed_case_count"),
                outcome=t.get("execution_status"),
                targets=(t.get("selection") or {}).get("targets", []),
                baseline=t.get("on_baseline_content"),
                failed=[r["node"] for r in t.get("named_failures", [])][:5],
                same_final=t.get("tree_hash") == end.get("code", {}).get("tree")
                if end and t.get("tree_hash")
                else None,
            )
            key = (t.get("files_sha256"), tuple(t.get("test_command") or []))
            if all(key):
                if key in tests:
                    row["repeat_test"] = tests[key]
                tests.setdefault(key, step)
        if actor == "1":
            req = load(ep / "api" / c["request"] / "http_request.raw")
            ctx = json.loads(req["messages"][-1]["content"])["decision_context"]
            if (ctx.get("budget") or {}).get("submission_decision"):
                row["can_sign"] = any(
                    x["function"]["name"] == "submit_integration" for x in req["tools"]
                )
                row["risk_hint"] = ctx.get("next_choice", "").startswith(
                    "This may be the last signer"
                )
        if not status and cid is None:
            raise ValueError("Missing response ID")
        seq.append(row)
    if status.get("status") == "closed":
        assert total == status["logical_tokens"]
        ev = load(ep / "boundary.json")["outcomes"]
        assert len(seq) == len([x for x in ev if x.get("status") != "team_budget_exhausted"])
        assert all(
            x["actor"] == e["worker_id"][-1]
            and x["tool"]
            == (
                (e.get("decision") or {}).get("action")
                or (
                    "format"
                    if e.get("status") == "model_format_feedback"
                    else {"completed": "staff_done", "worker_waiting": "staff_wait"}.get(
                        e.get("status"), "other"
                    )
                )
            )
            for x, e in zip(seq, ev)
        ), base.name
    for f in sorted((ep / "decisions").glob("*/decision.json")):
        d = load(f)
        if d["opportunity"] > len(seq):
            continue
        now[d["status"]] += 1
        for m in d.get("completed") or []:
            changes[m["operation"]] += 1
        seq[d["opportunity"] - 1]["osa"] = [
            m["operation"]
            + ":"
            + (m.get("member") or "")[-1:]
            + (":" + m["role"] if m.get("role") else "")
            for m in d.get("completed") or []
        ] or [d["status"]]
    summaries = []
    for k, events in orders.items():
        states = [e["stage"] for e in events]
        summaries.append(
            dict(
                id=k,
                step=events[0]["step"],
                first_matched=next(
                    (e["step"] for e in events if e["stage"] == "original_failures_rechecked"), None
                ),
                sources=[(x["owner"], x["version"], x["sequence"]) for x in events[0]["evidence"]],
                member=events[0]["editor"],
                evidence=len(events[0]["evidence"]),
                attempts=events[-1]["attempts"],
                edited=any(e.get("product_version") for e in events),
                matched="original_failures_rechecked" in states,
                correction=events[-1]["correction"],
                last=states[-1],
            )
        )
    assert sum(groups.values()) == total
    report = next((RUN / "scores/Q-D" / base.name).rglob("report.json"), None)
    scores = next(iter(load(report).values()))["tests_status"] if report and end else {}
    failures = {k: v["failure"] for k, v in scores.items() if v.get("failure")}
    return dict(
        through=datetime.fromtimestamp(
            calls[-1]["finished"], timezone(timedelta(hours=8))
        ).isoformat(timespec="seconds"),
        status=status.get("termination", "running"),
        passed=end.get("code", {}).get("resolved"),
        delivered_correct=end.get("delivery", {}).get("resolved"),
        failed_tests=failures,
        team=total,
        output=output,
        physical_in=total - output - inherited,
        calls=len(calls),
        by_group=groups,
        seconds=round(calls[-1]["finished"] - calls[0]["started"]),
        model_seconds=round(sum(c["seconds"] for c in calls)),
        decisions=now,
        operations=changes,
        orders=summaries,
        rejections=reject,
        worker_tokens=mem,
        worker_actions=seq,
    )


if __name__ == "__main__":
    data = {p.name: audit(p) for p in sorted((RUN / "generation/Q-D").iterdir())}
    print(
        json.dumps(
            dict(
                at=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
                tasks=data,
            ),
            ensure_ascii=False,
            indent=1,
        )
    )
