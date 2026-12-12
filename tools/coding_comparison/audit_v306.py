"""Read-only reconstruction of v306 from local SDK, provider and grader receipts."""

from collections import Counter
import csv
import json
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "artifacts/osa-role-v306"
OUT = ART / "audit-r1"


def read(path):
    return json.loads(path.read_bytes())


def dump(name, rows):
    with (OUT / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def metrics(rows):
    return dict(
        calls=len(rows),
        **{k: sum(x[k] for x in rows) for k in ("input", "cached", "output", "total", "nanoyuan")},
    )


def tally(rows, field):
    return {
        k: metrics([v for v in rows if v[field] == k]) for k in sorted({v[field] for v in rows})
    }


def group(part, ops):
    if not part.startswith("member_"):
        return part
    if len(ops) != 1:
        return "multiple_or_none"
    op = ops[0]
    if op in ("read_file", "search_file", "search_repository", "list_files", "locate_work", "find"):
        return "location"
    if op in ("replace_file", "create_file", "write_file", "delete_file", "diff_workspace"):
        return "implementation"
    if op in ("run_tests", "run_patch_review_tests", "read_test_result", "record_public_check"):
        return "verification"
    if op in (
        "send_message",
        "handoff_patch",
        "integrate_patch",
        "open_patch_review",
        "read_work_event",
    ):
        return "exchange"
    return "other"


def requests(root, key, ledger, seen):
    for role, directory in [
        ("opening", root / "opening-api"),
        ("osa", root / "episode/osa-api"),
        ("worker", root / "episode/api"),
    ]:
        if not directory.exists():
            continue
        for f in sorted(directory.rglob("request.json")):
            data = read(f)
            rid = data["physical_id"]
            paid = ledger[rid]
            assert rid not in seen and paid["task"] == key["task"] and paid["status"] == "settled"
            assert paid["arm"] == root.parents[1].name + "-" + key["arm"] + (
                "-opening" if role == "opening" else ""
            )
            seen.add(rid)
            u = json.loads(paid["usage"])
            payload = data["payload"]
            wire = payload["wire"]
            answer = read(f.parent / "http_response.raw")["choices"][0]
            ops = [t["function"]["name"] for t in answer["message"].get("tool_calls") or []]
            part = role
            if role == "worker":
                part = payload["member_id"] if wire.get("tools") else "summary"
            phase = (
                payload["request_id"].split(":")[-1]
                if role == "osa"
                else f.relative_to(directory).parts[0]
                if role == "opening"
                else part
            )
            assert u["prompt_tokens"] + u["completion_tokens"] == paid["tokens"]
            yield dict(
                **key,
                part=part,
                phase=phase,
                member=payload["member_id"] if role == "worker" else "OSA",
                input=u["prompt_tokens"],
                cached=u["prompt_cache_hit_tokens"],
                output=u["completion_tokens"],
                total=paid["tokens"],
                nanoyuan=paid["amount"],
                finish=answer.get("finish_reason"),
                operations=",".join(ops),
                category=group(part, ops),
                raw_request=str(f.relative_to(ROOT)),
            )


def actions(ep, key):
    calls = {}
    step = 0
    with (ep / "runtime/experience.jsonl").open() as src:
        for line in src:
            msg = json.loads(line)
            p = msg["payload"]
            if msg["kind"] == "model_response":
                for c in p["response"].get("choices", []):
                    for t in c["message"].get("tool_calls") or []:
                        calls[p["call_id"], t["id"]] = t["function"]
            if msg["kind"] != "model_tool_result":
                continue
            step += 1
            f = calls[p["call_id"], p["model_tool_call_id"]]
            w = p.get("world_response") or {}
            v = w.get("result") or {}
            a = json.loads(f["arguments"])
            ref = v.get("source_reference") or {}
            channel = v.get("channel_request") or {}
            selection = (v.get("selection_normalization") or {}).get("executed") or a.get(
                "selection"
            )
            counts = v.get("counts") or {}
            yield dict(
                **key,
                step=step,
                sequence=msg["sequence"],
                member=msg["worker_id"],
                tool=f["name"],
                ok=w.get("ok"),
                object=ref.get("object_id"),
                version=ref.get("version_id"),
                path=a.get("path") or a.get("path_prefix") or ",".join(v.get("paths") or []),
                recipient=v.get("recipient") or a.get("recipient") or channel.get("recipient"),
                channel=channel.get("status"),
                patch=v.get("patch_id") or channel.get("patch_id") or a.get("patch_id"),
                executed=v.get("executed"),
                passed=v.get("passed"),
                test_count=counts.get("tests_run"),
                failures=counts.get("failed"),
                errors=counts.get("errors"),
                selection=json.dumps(selection, ensure_ascii=False) if selection else None,
                reason=str((w.get("error") or {}).get("message", ""))[:200],
            )


def decisions(ep, key):
    repairs = {}
    worker_inputs = []
    for f in sorted((ep / "api").glob("*/request.json")):
        data = read(f)["payload"]
        if data["wire"].get("tools"):
            worker_inputs.append(
                (
                    f,
                    data["member_id"],
                    [
                        m["content"]
                        for m in data["wire"]["messages"]
                        if m["role"] == "user" and isinstance(m.get("content"), str)
                    ],
                )
            )
    for f in (ep / "osa-api").glob("*/request.json"):
        a = read(f)["payload"]
        if a["request_id"].endswith(":targeted_repair"):
            info = json.loads(a["wire"]["messages"][-1]["content"])
            repairs[a["request_id"].split(":")[-2]] = info["findings"]
    for f in sorted((ep / "decisions").glob("*/decision.json")):
        z = read(f)
        st = read(f.parent / "state.json")
        trigger = st["project_graph"]["trigger"]
        candidates = st["candidates"]
        assessment = f.parent / "assessment.json"
        phases = read(assessment) if assessment.exists() else []
        offered = Counter(
            op["dimension"] for v in candidates.values() for op in v.get("operations", [])
        )
        choices = []
        for action in phases:
            choice = (action.get("reply") or {}).get("choice")
            if choice in candidates:
                choices.extend(x["operation"] for x in candidates[choice]["operations"])
        reasons = repairs.get(z.get("key"), [])
        blocks = z.get("fallback_findings") or []
        recipient = wire = next_tool = None
        if z["status"] == "KEEP":
            path = read(f.parent / "proposal.json")["current_path"]
            recipient = path["actor"]
            hits = [
                q
                for q, actor, msgs in worker_inputs
                if actor == recipient
                and any(path["next_action"] in msg and z["key"] in msg for msg in msgs)
            ]
            if hits:
                assert len(hits) == 1
                wire = str(hits[0].relative_to(ROOT))
                next_tool = ",".join(
                    t["function"]["name"]
                    for t in read(hits[0].parent / "http_response.raw")["choices"][0][
                        "message"
                    ].get("tool_calls")
                    or []
                )
        yield dict(
            **key,
            opportunity=z["opportunity"],
            trigger=trigger["type"],
            actor=trigger.get("member"),
            available=st["resources"]["available_tokens"],
            menu=len(candidates),
            offered=",".join(sorted(offered)),
            initial=z.get("initial_choice"),
            proposed_operations=",".join(dict.fromkeys(choices)),
            phases=",".join(x["phase"] for x in phases),
            first_error=phases[0].get("error") if phases else None,
            repair_reason=reasons[0]["reason"][:400] if reasons else None,
            fallback=z.get("fallback_stage"),
            fallback_reason=blocks[0]["reason"][:400] if blocks else None,
            final=z["status"],
            keep_recipient=recipient,
            keep_wire=wire,
            keep_response=next_tool,
            source=z.get("disposition_source"),
            tokens=z["tokens"],
            raw_decision=str(f.relative_to(ROOT)),
        )


def main():
    OUT.mkdir(exist_ok=True)
    ledgerpath = ROOT / read(ART.with_name("osa-role-full-v306") / "protocol.json")["ledger"]
    with sqlite3.connect(ledgerpath.as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        ledger = {
            r["id"]: r for r in db.execute("select * from calls where arm glob 'osa-role-*-v306-*'")
        }
    seen = set()
    calls, events, sites, results = [], [], [], []
    for stage in ("window", "full"):
        for r in read(ART / (stage + "-results.json"))["rows"]:
            root = ROOT / r["source"]
            ep = root / "episode"
            key = dict(stage=stage, task=r["task"], arm=r["arm"])
            bill = list(requests(root, key, ledger, seen))
            total = metrics(bill)
            assert (total["calls"], total["total"], total["nanoyuan"]) == (
                r["calls"],
                r["new_tokens"],
                r["nanoyuan"],
            )
            trace = list(actions(ep, key))
            tests = [
                t
                for t in trace
                if t["tool"] in ("run_tests", "run_patch_review_tests") and t["executed"] is True
            ]
            assert len(tests) == sum(1 for v in r["events"] if v.get("executed"))
            if stage == "full" and r["arm"] == "F0+":
                parts = list(decisions(ep, key))
                assert sum(x["tokens"] for x in parts) == sum(
                    x["total"] for x in bill if x["part"] == "osa"
                )
                sites.extend(parts)
            evidence = {}
            if stage == "full":
                result = read(root / "endpoints.json")
                assert (
                    result["code"]["resolved"] == r["code"]
                    and result["delivery"]["resolved"] == r["delivery"]
                )
                report = next((ROOT / result["code"]["receipt"]).parent.rglob("report.json"))
                rs = read(report)[r["task"]]
                assert rs["resolved"] == r["code"]
                evidence = {
                    k: dict(passed=len(v["success"]), failures=v["failure"])
                    for k, v in rs["tests_status"].items()
                    if k in ("FAIL_TO_PASS", "PASS_TO_PASS")
                }
                evidence.update(
                    report=str(report.relative_to(ROOT)),
                    version=result["code"]["source_reference"],
                    patch=result["code"]["patch"],
                    code=r["code"],
                    delivery=r["delivery"],
                )
            calls.extend(bill)
            events.extend(trace)
            runtime = (
                read(root / "generation-status.json")["finished"]
                - read(root / "started.json")["time"]
            )
            results.append(
                dict(
                    **key,
                    totals=total,
                    by_part=tally(bill, "part"),
                    generation_seconds=round(runtime, 1),
                    actions=len(trace),
                    rejected=dict(Counter(t["tool"] for t in trace if t["ok"] is False)),
                    tests=len(tests),
                    test_pass=sum(t["passed"] is True for t in tests),
                    official=evidence,
                )
            )
    assert seen == set(ledger)
    dump("requests", calls)
    dump("actions", events)
    dump("decisions", sites)
    summary = dict(ledger=metrics(calls), arms={}, rows=results)
    for arm in sorted({x["arm"] for x in calls}):
        subset = [x for x in calls if x["arm"] == arm]
        summary["arms"][arm] = dict(
            totals=metrics(subset),
            by_part=tally(subset, "part"),
            by_phase=tally(subset, "phase"),
            by_category=tally(subset, "category"),
        )
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    print(len(calls), len(events), len(sites), summary["ledger"])


if __name__ == "__main__":
    main()
