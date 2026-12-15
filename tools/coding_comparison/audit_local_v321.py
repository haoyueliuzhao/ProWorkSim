"""Read-only audit of v320/v321 local models. Rebuild the two small review artifacts."""

from collections import Counter
import csv
import hashlib
import json
import re

from audit_local_v320 import A, EDITS, LOOK, ROOT, RUN, read
from grade_evidence_v321 import evidence

OUT = ROOT / "artifacts/local-v321"
# Product trees on this frozen panel. Other paths are listed explicitly for inspection.
TREES = (
    "xarray/",
    "django/",
    "sympy/",
    "lib/matplotlib/",
    "astropy/",
    "pylint/",
    "src/_pytest/",
    "sklearn/",
    "sphinx/",
)


def product(path):
    return path.startswith(TREES) and not any(
        k in path.split("/") for k in ("tests", "testing", "test")
    )


def parse_call(raw):
    fs = raw["choices"][0]["message"].get("tool_calls") or []
    if len(fs) != 1:
        return "other", {}
    fn = fs[0]["function"]
    try:
        args = json.loads(fn["arguments"])
    except (ValueError, TypeError):
        args = {}
    return fn["name"], args if isinstance(args, dict) else {}


def workers(base, final):
    ep = base / "episode"
    calls = [c for c in read(base / "local-calls.json") if c["role"] == "worker"]
    outcomes = [
        (step, r)
        for step, r in enumerate(read(ep / "boundary.json")["outcomes"], 1)
        if r["status"] not in ("team_budget_exhausted", "model_budget_exhausted")
    ]
    seen = set()
    events = []
    for (step, r), c in zip(outcomes, calls, strict=True):
        actor = c["member"]
        assert actor == r["worker_id"]
        folder = ep / "api" / c["request"]
        q = read(folder / "http_request.raw")
        reply = read(folder / "http_response.raw")
        assert reply["id"] == c["provider_response_id"]
        name, args = parse_call(reply)
        b = json.loads(q["messages"][-1]["content"])
        ctx = b["decision_context"]
        org = b["organization_context"]
        opts = {x["function"]["name"] for x in q["tools"]}
        assert org["member"] == actor
        rr = r.get("response") or {}
        data = rr.get("result") or {}
        err = rr.get("error") or {}
        ok = rr.get("ok") is True
        ref = data.get("source_reference")
        event = dict(
            step=step,
            actor=actor,
            tool=name,
            ok=ok,
            tokens=c["total_tokens"],
            graph=org["organization_version"],
            status=r["status"],
        )
        if err:
            event["error"] = err.get("rejection", {}).get("code") or err.get("type", "unknown")
        if name in LOOK and ok and ref:
            sig = json.dumps([actor, name, args, ref], sort_keys=True)
            if sig in seen:
                event["repeat"] = True
            seen.add(sig)
            if data.get("repeated_lookup"):
                event["repeat_feedback"] = True
        if name in EDITS:
            event["paths"] = data.get("paths") or [args.get("path", "")]
            event["version"] = ref
            if "confirm_overwrite" in args:
                event["confirmed"] = True
        if name == "fix_patch":
            desc = next(
                t["function"]["description"] for t in q["tools"] if t["function"]["name"] == name
            )
            event.update(
                task_ids=args.get("task_ids"),
                empty_list_advertised="task_ids=[] explicitly records no task binding" in desc,
            )
        if "files_sha256" in data and name in EDITS | {"fix_patch", "run_tests"}:
            event["files_sha256"] = data["files_sha256"]
        if name in ("handoff_patch", "integrate_patch", "fix_patch"):
            event["patch_id"] = data.get("patch_id", args.get("patch_id"))
        if name == "send_message":
            event["message"] = (
                "delivered"
                if data.get("message_sequence")
                else ("pending" if data.get("channel_request") else "rejected")
            )
        if name == "run_tests":
            event.update(
                executed=data.get("executed") is True,
                cases=(data.get("counts") or {}).get("tests_run"),
                tested_tree=(data.get("versioned_test") or {}).get("tree_hash"),
                passed=data.get("passed"),
                version=ref,
                final_source=bool(ref and ref == final),
            )
        if actor == A:
            current = ctx["current_delivery"]
            event.update(
                can_submit="submit_integration" in opts,
                alert=ctx["budget"]["submission_decision"],
                explicit="submit_integration" in ctx.get("next_choice", ""),
                paths_before=current["changed_count"],
            )
        if name in (
            "handoff_patch",
            "integrate_patch",
            "adopt_evidence",
            "fix_patch",
            "complete_evidence",
        ):
            event["accepted"] = bool(ok and not data.get("channel_request"))
        events.append(event)
    return events


def dynamics(base, events):
    ep = base / "episode"
    ds = read(ep / "result.json")["decisions"]
    fits = {
        r["step"]: r.get("opportunity") or {}
        for r in map(json.loads, (ep / "fit.jsonl").read_text().splitlines())
    }
    gates = {g["step"]: g for g in map(json.loads, (ep / "gate.jsonl").read_text().splitlines())}
    assignments = {a["assignment_id"]: a for a in read(ep / "assignment-ledger.json")}
    history = set()
    recent = {}
    changed = []
    dims = Counter()
    offers = Counter()
    for i, d in enumerate(ds):
        step = d["opportunity"]
        path = ep / "decisions" / f"{step:04d}"
        if d.get("key") and (path / "state.json").exists():
            state = read(path / "state.json")
            assert state["decision_key"] == d["key"]
            offers.update(
                set(
                    op["dimension"]
                    for candidate in state["candidates"].values()
                    for op in candidate["operations"]
                )
            )
        if d["status"] != "CHANGE":
            continue
        a = assignments[d["key"]]
        before, after = [
            read(ep / "graph-objects" / (d[k] + ".json"))["data"] for k in ("base", "after")
        ]
        assert before["version"] == d["version_before"] and after["version"] == d["version_after"]
        diff = [k for k in before if k != "version" and before[k] != after[k]]
        ops = d["completed"]
        dims.update(set(x["dimension"] for x in ops))
        sig = json.dumps(ops, sort_keys=True)
        who = a["producer_id"]
        nxt = next((j["opportunity"] for j in ds[i + 1 :] if j["status"] == "CHANGE"), 10**6)
        remaining = [r for r in events if r["step"] > step]
        window = [r for r in remaining if r["step"] <= nxt and r["actor"] == who]
        first = remaining[0] if remaining else {}
        turn = next((x["member"] for x in ops if x["operation"] == "TURN"), None)
        gate = gates[step]
        item = dict(
            step=step,
            new_observation=gate["observation"],
            work_event=gate["event"],
            public_signal=bool(fits.get(step, {}).get("public_signal")),
            gate_action=gate["action"],
            findings=fits.get(step, {}).get("workload", {}).get("findings", []),
            review=(read(path / "assessment.json")[-1].get("reply") or {}).get("review"),
            gap=(read(path / "assessment.json")[-1].get("reply") or {}).get("gap"),
            priority_before=before["priority"],
            priority_after=after["priority"],
            from_version=before["version"],
            to_version=after["version"],
            diff=diff,
            ops=[x["operation"] for x in ops],
            producer=who,
            recipient=a["receiver_id"],
            expected=a["expected"],
            repeat_actions=sig in history,
            signals=fits.get(step, {}).get("possible_gaps", []),
            before_next_change=len(window),
            turn=turn,
            next_actor=first.get("actor"),
            next_version=first.get("graph"),
            native_products=len(a["native_products"]),
            artifacts=len(a["artifacts"]),
        )
        for key in ("owner", "reviewer"):
            for task, row in before["work"].items():
                if task not in after["work"]:
                    continue
                prev = row[key]
                now = after["work"][task][key]
                if now == prev:
                    continue
                last = recent.get((key, task))
                rev = last and last[0] == now and last[1] == prev
                item.setdefault("transfers", []).append(
                    dict(
                        task=task,
                        key=key,
                        old=prev,
                        new=now,
                        back_after=step - last[2] if rev else None,
                    )
                )
                recent[key, task] = (prev, now, step)
        history.add(sig)
        changed.append(item)
    assert len(changed) == len(assignments)
    return dict(
        changes=changed,
        suppressed=sum(g["suppressed"] for g in gates.values()),
        decisions=Counter(d["status"] for d in ds),
        dimensions=dims,
        offered=offers,
        exceptions=[
            dict(step=d["opportunity"], reason=d.get("error"))
            for d in ds
            if d["status"] == "partial"
        ],
    )


def endpoints(base):
    end = read(base / "endpoints.json")
    code = end["code"]
    patch = (base / "locked.patch").read_bytes()
    assert hashlib.sha256(patch).hexdigest() == code["patch"] and code["empty"] == (not patch)
    paths = [
        s[11:].split(" b/", 1)[0].removeprefix("a/")
        for s in patch.decode().splitlines()
        if s.startswith("diff --git ")
    ]
    assert bool(paths) == bool(patch)
    label = (
        "product" if any(product(path) for path in paths) else ("auxiliary" if paths else "empty")
    )
    statuses = {}
    failed_tests = {}
    for k, rec in end.items():
        if rec["tree"]:
            assert rec["tree"] == code["tree"] and rec["patch"] == code["patch"]
        if rec.get("receipt"):
            receipt = ROOT / rec["receipt"]
            assert read(receipt)["resolved"] == rec["resolved"]
            if k == "code" and rec["resolved"] is not None:
                (report,) = receipt.parent.rglob("report.json")
                official = read(report)[base.name]
                assert official["resolved"] == rec["resolved"]
                failed_tests = {
                    suite: part["failure"]
                    for suite, part in official["tests_status"].items()
                    if part.get("failure") and suite in ("FAIL_TO_PASS", "PASS_TO_PASS")
                }
            if rec["resolved"] is None:
                assert evidence(receipt.parent, base.name, patch)
        statuses[k] = rec["status"]
    return dict(
        tree=code["tree"],
        patch_hash=code["patch"],
        failed_tests=failed_tests,
        paths=paths,
        kind=label,
        code=code["resolved"],
        delivery=end["delivery"]["resolved"],
        submitted=bool(end["delivery"]["tree"]),
        sources=statuses,
        ref=code["source_reference"],
    )


def public_counts(base, events):
    missing = []
    reports = sorted((base / "episode/public-test-rpc").glob("test-*/response.json"))
    executed = [e for e in events if e.get("executed")]
    for p, e in zip(reports, executed, strict=True):
        r = read(p)
        assert e["cases"] == r["counts"]["tests_run"]
        assert e["version"] == r["execution"]["source_reference"]
        if e["cases"] is None:
            text = r["groups"]["public_repository_tests"]["output"]
            match = re.search(r"^Ran (\d+) tests? in ", text, re.M)
            missing.append(
                dict(
                    step=e["step"],
                    folder=p.parent.name,
                    stdout_count=int(match[1]) if match else None,
                    failures=re.findall(r"^(?:FAIL|ERROR): (.{1,140})", text, re.M)[:8],
                    error=r["test_evidence"].get("error"),
                )
            )
    return missing


def main():
    rows = []
    summary = {}
    prior = {
        (r["arm"], r["task"]): r
        for r in read(ROOT / "artifacts/local-v320/single-pair-audit.json")["rows"]
    }
    protocol = read(OUT / "protocol.json")
    for version in ("v320", "v321"):
        plan = read(ROOT / f"artifacts/local-{version}/protocol.json")
        assert all(
            plan[k] == protocol[k]
            for k in (
                "pilot",
                "rows",
                "models",
                "seed",
                "team_tokens",
                "context",
                "max_output",
                "mode",
                "controls",
            )
        )
        gen = RUN / f"generation/osa-local-{version}"
        raw = read(gen / "summary.json")
        summary[version] = raw["physical"]
        for row in raw["rows"]:
            if row["state"] == "not_started":
                continue
            group, task = row["group"], row["task"]
            base = gen / group / task
            print(group, task, flush=True)
            ends = endpoints(base)
            assert row["state"] == "closed" and all(ends[k] == row[k] for k in ("code", "delivery"))
            assert ends["submitted"] == (row["termination"] == "terminal_DELIVERED")
            info = dict(
                group=group,
                task=task,
                **ends,
                tokens=row["usage"]["tokens"],
                usage=row["by_role"],
                termination=row["termination"],
            )
            assert (
                info["tokens"]
                == read(base / "generation-status.json")["logical_tokens"]
                <= plan["team_tokens"]
            )
            if version == "v321":
                opening = read(base / "opening.json")
                assert opening == read(gen / "openings" / group[0] / task / "seed.json")
                events = workers(base, ends["ref"])
                assert len(events) == row["by_role"]["worker"]["calls"]
                info.update(
                    opening=opening["status"],
                    initial_members=len(opening["graph"]["members"]),
                    duty=(opening["selection"] or {}).get("duty"),
                    events=events,
                    missing_test_counts=public_counts(base, events),
                    **dynamics(base, events),
                )
            else:
                info["prior_counts"] = prior[group, task]["counts"]
            rows.append(info)
    assert len(rows) == len(set((r["group"], r["task"]) for r in rows)) == 96
    for r in rows:
        known = {x["tree"] for x in rows if x["task"] == r["task"] and x["code"] is True}
        r["peer_tests_matching_passed_trees"] = [
            e["step"]
            for e in r.get("events", [])
            if e["actor"] != A and e.get("tested_tree") in known
        ]
    with (OUT / "audit-96.csv").open("w", newline="", encoding="utf-8-sig") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(
            [
                "组",
                "题目",
                "代码原判",
                "正式提交",
                "交付原判",
                "补丁分类",
                "涉及路径",
                "团队token",
                "成员调用",
                "开局",
                "改组次数",
                "终止原因",
            ]
        )
        for r in rows:
            out.writerow(
                [
                    r["group"],
                    r["task"],
                    r["code"],
                    r["submitted"],
                    r["delivery"],
                    r["kind"],
                    " | ".join(r["paths"]),
                    r["tokens"],
                    r["usage"]["worker"]["calls"],
                    r.get("opening"),
                    len(r.get("changes", [])),
                    r["termination"],
                ]
            )
    with (OUT / "audit-96.jsonl").open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(summary)


if __name__ == "__main__":
    main()
