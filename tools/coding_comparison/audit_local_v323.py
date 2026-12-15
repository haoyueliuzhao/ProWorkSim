"""Rebuild the v323 evidence overlay from existing files only, without dispatch or scoring."""

import ast
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_local_v321 import read, workers, parse_call, A, RUN, ROOT, LOOK, EDITS
from evidence_local_v323 import duties, links, tests
from proworksim.repository_sources_v054 import tree_manifest

ART = ROOT / "artifacts/local-v323"
GEN = RUN / "generation/osa-local-v323"
P = read(ART / "protocol.json")
ISSUE = "astropy__astropy-14508"
MODULE = "astropy/io/fits/card.py"
PYTEST = "pytest-dev__pytest-8399"


def source(base, actor, ref):
    path = (
        base
        / "episode/prepared/world/control/versions"
        / ref["object_id"]
        / ref["version_id"]
        / (actor + ".json")
    )
    buf = read(path)
    return buf["files"], buf["entry_metadata"]


def review(base):
    ends = read(base / "endpoints.json")
    task = base.name
    code, delivery = ends["code"], ends["delivery"]
    locked = (base / "locked.patch").read_bytes()
    assert hashlib.sha256(locked).hexdigest() == code["patch"] == delivery["patch"]
    assert code["tree"] == delivery["tree"] and code["resolved"] == delivery["resolved"]
    assert code["empty"] == (not locked)
    assert code["source_reference"] == delivery["source_reference"]
    f, m = source(base, A, code["source_reference"])
    assert tree_manifest(f, m)["tree_sha256"] == code["tree"]
    receipts = {}
    for label, item in ends.items():
        if not item.get("receipt"):
            continue
        target = (ROOT / item["receipt"]).parent
        (report,) = target.rglob("report.json")
        log = (report.parent / "run_instance.log").read_text(errors="replace")
        out = (report.parent / "test_output.txt").read_text(errors="replace")
        raw = read(report)[task]
        assert (report.parent / "patch.diff").read_bytes() == locked
        assert read(target / "score.json")["resolved"] == item["resolved"]
        if item["resolved"] is not None:
            assert raw["resolved"] == item["resolved"] and raw["infra_failure"] is False
        receipts[label] = dict(
            original=raw.get("infra_failure_reason"),
            raw_resolved=raw["resolved"],
            install_warning="No matching distribution found for setuptools==68.0.0" in out,
            suites={
                k: dict(passed=len(v["success"]), failed=v["failure"])
                for k, v in raw.get("tests_status", {}).items()
                if k in ("FAIL_TO_PASS", "PASS_TO_PASS")
            },
        )
        if item["resolved"] is None:
            assert task == ISSUE and raw["infra_failure_reason"] == "network_unreachable"
            assert f"Applied patch {MODULE} cleanly." in log and ">>>>> Test Exit Code: 4" in out
            if base.parent.name == "Q-S":
                assert (
                    MODULE not in f
                    and "deleted file mode" in locked.decode()
                    and "No module named 'astropy.io.fits.card'" in out
                )
                receipts[label]["candidate_defect"] = "required_module_deleted"
            else:
                assert base.parent.name == "Q-I"
                try:
                    ast.parse(f[MODULE])
                except IndentationError as exc:
                    assert (
                        exc.lineno == 1330
                        and "line 1330" in out
                        and "IndentationError: unexpected indent" in out
                    )
                    receipts[label]["candidate_defect"] = "indentation_error_line_1330"
                else:
                    raise ValueError("No candidate-local error")
    if code["resolved"] is None:
        assert len(receipts) == 2 and all("candidate_defect" in r for r in receipts.values())
    return dict(
        raw_code=code["resolved"],
        raw_delivery=delivery["resolved"],
        raw_status=code["status"],
        empty=code["empty"],
        tree=code["tree"],
        locked_sha256=code["patch"],
        diagnostic_pass=code["resolved"] is True,
        receipts=receipts,
    )


def decisions(base, events):
    ep = base / "episode"
    result = read(ep / "result.json")
    assert base.parent.name == "Q-D" or not result["decisions"]
    rows = []
    gates = (
        {x["step"]: x for x in map(json.loads, (ep / "gate.jsonl").read_text().splitlines())}
        if (ep / "gate.jsonl").exists()
        else {}
    )
    for j in result["decisions"]:
        step = j["opportunity"]
        path = ep / "decisions" / f"{step:04d}"
        state = read(path / "state.json")
        tr = read(path / "assessment.json")
        reply = tr[-1].get("reply") or {}
        options = set(tr[0]["menu"]["available"])
        offered = sorted(
            {
                x["dimension"]
                for k, c in state["candidates"].items()
                if k in options
                for x in c["operations"]
            }
        )
        nxt = next((e for e in events if e["step"] > step), None)
        ops = j.get("completed", [])
        if j["status"] == "CHANGE":
            pre, post = [
                read(ep / "graph-objects" / (j[t] + ".json"))["data"] for t in ("base", "after")
            ]
            assert nxt and nxt["graph"] == post["version"] == j["version_after"]
            assert any(v != post[k] for k, v in pre.items() if k != "version")
        rows.append(
            dict(
                step=step,
                status=j["status"],
                gap=reply.get("gap"),
                review=reply.get("review"),
                errors=[x["error"] for x in tr if x.get("error")],
                offered=offered,
                done=ops,
                already_present=len(j.get("already_present", [])),
                already_queued=len(j.get("already_queued", [])),
                old_gate=gates[step]["old_gate"],
                observation=gates[step]["observation"],
                event=gates[step]["event"],
                next_member=nxt["actor"] if nxt else None,
                trigger=gates[step]["signals"],
            )
        )
    return dict(
        decisions=rows,
        scope_windows=duties(ep, events),
        suppressed=[s for s, g in gates.items() if g["suppressed"]]
        if base.parent.name == "Q-D"
        else [],
    )


def episode(base):
    ep = base / "episode"
    pre = read(ep / "actor/preflight.json")
    status = read(base / "generation-status.json")
    assert (
        pre["passed"]
        and pre["exact_complete_tree"]
        and status["termination"] == "terminal_DELIVERED"
    )
    opening = read(base / "opening.json")
    arm = base.parent.name[-1]
    if arm in "ID":
        assert opening == read(GEN / "openings/Q" / base.name / "seed.json")
    end = review(base)
    code = read(base / "endpoints.json")["code"]
    events = workers(base, code["source_reference"])
    calls = read(base / "local-calls.json")
    begin = read(base / "started.json")["time"]
    cumulative = opening["tokens"]
    wc = []
    for c in calls:
        assert (
            c["model"] == P["models"]["Q"]["repo"] and c["revision"] == P["models"]["Q"]["revision"]
        )
        cumulative += c["total_tokens"]
        if c["role"] == "worker":
            wc.append((c, cumulative))
    assert cumulative == status["logical_tokens"] <= P["team_tokens"]
    kinds = Counter()
    route = []
    addressed = []
    for e, (c, cost) in zip(events, wc, strict=True):
        loc = ep / "api" / c["request"]
        req = read(loc / "http_request.raw")
        assert (
            req["chat_template_kwargs"]["enable_thinking"] is False
            and req["temperature"] == req["top_p"] == 1
            and req["seed"] == 318
        )
        current = json.loads(req["messages"][-1]["content"])
        ctx = current["decision_context"]
        for key, body in addressed:
            if key["recipient"] == e["actor"]:
                key["later_requests"] += 1
                if any(
                    body in content or json.dumps(body, ensure_ascii=False)[1:-1] in content
                    for content in (msg.get("content") or "" for msg in req["messages"])
                ):
                    key["body_in_requests"].append(e["step"])
        a, args = parse_call(read(loc / "http_response.raw"))
        assert a == e["tool"]
        if a in EDITS or a in {
            "complete_work",
            "fix_patch",
            "handoff_patch",
            "integrate_patch",
            "run_tests",
            "submit_integration",
            "send_message",
            "adopt_evidence",
            "complete_evidence",
        }:
            item = {
                **e,
                "cumulative_tokens": cost,
                "elapsed_to_reply_s": round(c["finished"] - begin, 2),
            }
            if a == "send_message" and e["message"] == "delivered":
                item.update(recipient=args["recipient"], later_requests=0, body_in_requests=[])
                addressed.append((item, args["body"]))
            if a == "complete_work":
                item["org_status_available"] = any(
                    x["function"]["name"] == "org_status" for x in req["tools"]
                )
                item["fix_patch_available"] = any(
                    x["function"]["name"] == "fix_patch" for x in req["tools"]
                )
                item["guidance"] = ctx.get("next_choice")
            if a == "run_tests":
                outcome = read(ep / "boundary.json")["outcomes"][e["step"] - 1]
                result = (outcome.get("response") or {}).get("result") or {}
                item["classification"] = result.get("case_status") or e.get("error") or e["status"]
                kinds[item["classification"]] += 1
            if a in ("fix_patch", "complete_work", "handoff_patch", "integrate_patch"):
                item["binding"] = {
                    k: args[k]
                    for k in ["task_id", "task_ids", "patch_id", "to_member"]
                    if k in args
                }
            if a == "integrate_patch":
                res = (
                    read(ep / "boundary.json")["outcomes"][e["step"] - 1]["response"].get("result")
                    or {}
                )
                item["conflicts"] = res.get("conflicts")
            if a == "submit_integration":
                item.update(
                    empty_warning="EMPTY" in ctx["next_choice"],
                    submission_window=ctx["budget"]["submission_decision"],
                    latest=current["task_context"]["validation_scope"].get("latest"),
                    duties=[
                        a["member_assignment"]["duties"]
                        for a in current["organization_context"]["assignments"]
                    ],
                    available=ctx["workspace"]["available_count"],
                    included=ctx["workspace"]["included"],
                    before=ctx["budget"]["team_before_current_request"],
                )
                assert e["ok"] and e["actor"] == A and (e["paths_before"] == 0) == end["empty"]
            route.append(item)
    assert sum(e["tool"] == "submit_integration" for e in route) == 1
    return dict(
        task=base.name,
        arm=arm,
        initial_tree=pre["tree_sha256"],
        opening=opening["status"],
        initial_size=len(opening["graph"]["members"]) if opening["graph"] else 1,
        tokens=cumulative,
        opening_tokens=opening["tokens"],
        wall_seconds=round(status["finished"] - begin, 2),
        by_role={
            role: dict(
                tokens=sum(c["total_tokens"] for c in calls if c["role"] == role),
                calls=sum(c["role"] == role for c in calls),
            )
            for role in ["osa", "worker", "condenser"]
        },
        member_tokens=dict(
            Counter(
                {
                    a: sum(e["tokens"] for e in events if e["actor"] == a)
                    for a in set(e["actor"] for e in events)
                }
            )
        ),
        queries=sum(e["tool"] in LOOK for e in events),
        test_status=kinds,
        tests=tests(ep, code["tree"], code["source_reference"]),
        format_rejected=sum(e["status"] == "model_format_feedback" for e in events),
        tool_errors=Counter(e["error"] for e in events if e.get("error")),
        path=route,
        patch_events=links(events),
        **end,
        **decisions(base, events),
    )


def main():
    records = [episode(GEN / g / t) for g in P["routes"] for t in P["pilot"]]
    for t in P["pilot"]:
        rr = [x for x in records if x["task"] == t]
        assert len(rr) == 4 and len(set(x["initial_tree"] for x in rr)) == 1
        assert read(GEN / "Q-I" / t / "opening.json") == read(GEN / "Q-D" / t / "opening.json")
        assert (
            read(GEN / "Q-I" / t / "episode/opening-contract.json")["receipt"]["after"]
            == read(GEN / "Q-D" / t / "episode/opening-contract.json")["receipt"]["after"]
        )
    private = next(
        e["version"]
        for r in records
        if r["task"] == PYTEST and r["arm"] == "D"
        for e in r["path"]
        if e["step"] == 27
    )
    files, meta = source(GEN / "Q-D" / PYTEST, "member_002", private)
    private_hash = tree_manifest(files, meta)["tree_sha256"]
    assert [
        r["arm"]
        for r in records
        if r["task"] == PYTEST and r["diagnostic_pass"] and r["tree"] == private_hash
    ] == ["S", "K", "I"]
    raw = read(GEN / "summary.json")
    assert (
        sum(r["tokens"] for r in records)
        - sum(r["opening_tokens"] for r in records if r["arm"] == "I")
        == raw["physical"]["tokens"]
    )
    proofs = {}
    for label in ["gold", "empty"]:
        folder = GEN.parent.parent / "scores" / "osa-local-v323" / label / ISSUE
        text = next(folder.rglob("test_output.txt")).read_text(errors="replace")
        proofs[label] = dict(
            setuptools_error="No matching distribution found for setuptools==68.0.0" in text,
            score=read(folder / "score.json")["resolved"],
        )
    # Check a separate adoption chain independently of the assignment journal.
    d = next(r for r in records if r["arm"] == "D" and r["task"] == ISSUE)
    activation = next(
        z for z in d["decisions"] if any(o["operation"] == "INTEGRATE" for o in z["done"])
    )
    op = next(o for o in activation["done"] if o["operation"] == "INTEGRATE")
    integration = next(
        e
        for e in d["path"]
        if e["tool"] == "integrate_patch"
        and e["ok"]
        and e["actor"] == op["member"]
        and e["patch_id"] == op["patch"]
        and e["step"] > activation["step"]
    )
    check = next(
        e
        for e in d["path"]
        if e["tool"] == "run_tests"
        and e["executed"]
        and e["actor"] == op["member"]
        and e["version"] == integration["version"]
        and e["step"] > integration["step"]
    )
    line = next(i for i in d["scope_windows"] if i["start"] == activation["step"])
    graph_hash = read(
        GEN / "Q-D" / ISSUE / "episode/decisions" / f"{integration['step']:04d}" / "decision.json"
    )["after"]
    roles = read(GEN / "Q-D" / ISSUE / "episode/graph-objects" / (graph_hash + ".json"))["data"][
        "roles"
    ]
    assert [op["task"], op["member"], op["role"]] in roles.values()
    corrected = dict(
        task=ISSUE,
        arm="D",
        assignment=activation["step"],
        role=op["role"],
        first_action=integration["step"],
        verification=check["step"],
        verification_result=check["classification"],
        old_window_end=line["end"],
        still_active_after_integration=True,
    )
    samples = {}
    for point in map(
        json.loads, (GEN.resolve().parent / "test-cpu-samples.jsonl").read_text().splitlines()
    ):
        samples.setdefault(point["path"], []).append(point["cpu_us"])
    export = dict(
        sampled_test_cpu_seconds={
            p: (max(v) - min(v)) / 1e6 if len(v) > 1 else None for p, v in samples.items()
        },
        duty_audit_overlay=corrected,
        as_of=raw["as_of"],
        physical=raw["physical"],
        pytest_private_002_step27_tree=private_hash,
        astropy_controls=proofs,
        records=records,
    )
    (ART / "audit.json").write_text(json.dumps(export, indent=2, ensure_ascii=False) + "\n")
    with (ART / "audit.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(
            [
                "实例",
                "组",
                "逻辑token",
                "回合秒",
                "初始人数",
                "改组",
                "Worker调用",
                "空提交",
                "原始代码评分",
                "原始交付评分",
                "诊断通过",
                "测试请求",
                "实际执行",
                "显式发布",
                "签署人合入",
            ]
        )
        for r in records:
            w.writerow(
                [
                    r["task"],
                    r["arm"],
                    r["tokens"],
                    r["wall_seconds"],
                    r["initial_size"],
                    sum(d["status"] == "CHANGE" for d in r["decisions"]),
                    r["by_role"]["worker"]["calls"],
                    r["empty"],
                    r["raw_code"],
                    r["raw_delivery"],
                    r["diagnostic_pass"],
                    sum(r["test_status"].values()),
                    len(r["tests"]),
                    sum(e["tool"] == "fix_patch" and e["ok"] for e in r["path"]),
                    sum(
                        e["actor"] == A and e["tool"] == "integrate_patch" and e["ok"]
                        for e in r["path"]
                    ),
                ]
            )
    print(len(records), private_hash, proofs)


if __name__ == "__main__":
    main()
