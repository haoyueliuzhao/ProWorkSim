"""Offline v308/v308.1 audit. No scoring, generation, or live ledger changes."""

from collections import Counter, defaultdict
import csv
import json
import re
import sqlite3
from audit_v308 import BASE, ROOT, read, stream
from audit_v307 import EDIT, TEST, signature

OUT = ROOT / "artifacts" / "osa-v308-audit"
RUN = ROOT / "runs/coding-baselines-25-20261130/generation"
PLAN = read(ROOT / "artifacts" / BASE / "protocol.json")


def usage(records):
    out = Counter()
    for r in records:
        if r["status"] != "settled":
            out[r["status"]] += 1
            continue
        v = json.loads(r["usage"])
        assert v["prompt_tokens"] + v["completion_tokens"] == r["tokens"]
        out.update(
            calls=1,
            tokens=r["tokens"],
            input=v["prompt_tokens"],
            output=v["completion_tokens"],
            cached=v["prompt_cache_hit_tokens"],
            nanoyuan=r["amount"],
        )
    return dict(out)


def chronology(ep):
    requests = {}
    step = {}
    pending = {}
    events = []
    visible = {}
    for f in (ep / "api").glob("*/request.json"):
        raw = f.parent / "http_response.raw"
        if not raw.exists() or not raw.stat().st_size:
            continue
        rid = read(raw)["id"]
        requests[rid] = f
    for ev in stream(ep / "runtime/experience.jsonl"):
        p = ev["payload"]
        if ev["kind"] == "model_response":
            n = int(p["opportunity_id"].split("-")[-1])
            rid = p["service_completion_id"]
            step[rid] = (n, ev["worker_id"])
            for call in p["response"]["choices"][0]["message"].get("tool_calls") or []:
                pending[p["call_id"], call["id"]] = (n, call["function"])
        if ev["kind"] != "model_tool_result":
            continue
        n, fn = pending[p["call_id"], p["model_tool_call_id"]]
        reply = p.get("world_response") or {}
        if not reply.get("ok"):
            continue
        res = reply.get("result") or {}
        args = json.loads(fn["arguments"])
        tool = fn["name"]
        a = ev["worker_id"]
        item = dict(at=n, who=a, tool=tool, seq=ev["sequence"])
        if tool == "send_message":
            body = args.get("body")
            if not body:
                continue
            visible[n] = (args.get("recipient"), body)
            item.update(
                recipient=args.get("recipient"),
                message_sequence=res.get("message_sequence"),
                body_sha256=signature(body),
            )
        elif tool in TEST and res.get("executed"):
            item.update(
                source=res.get("source_reference"),
                passed=res.get("passed"),
                selection=(res.get("selection_normalization") or {}).get("executed")
                or args.get("selection"),
                counts=res.get("counts"),
            )
        elif tool in EDIT:
            item.update(path=args.get("path"))
        elif tool not in (
            "integrate_patch",
            "fix_patch",
            "handoff_patch",
            "submit_integration",
            "complete_evidence",
            "adopt_evidence",
            "review_evidence",
            "record_public_check",
        ):
            continue
        events.append(item)
    for e in events:
        if e["tool"] != "send_message":
            continue
        recipient, body = visible[e["at"]]
        e["presented"] = None
        forms = (body, json.dumps(body, ensure_ascii=False)[1:-1], json.dumps(body)[1:-1])
        for rid, (n, actor) in sorted(step.items(), key=lambda item: item[1][0]):
            if n <= e["at"] or actor != recipient:
                continue
            if rid not in requests:
                continue
            if rid not in visible:
                visible[rid] = [
                    m["content"]
                    for m in read(requests[rid])["payload"]["wire"]["messages"]
                    if m["role"] == "user" and isinstance(m.get("content"), str)
                ]
            if any(s in txt for txt in visible[rid] for s in forms):
                e["presented"] = n
                break
    return events


def episode(row, batch, records):
    d = ROOT / row["source"]
    ep = d / "episode"
    end = read(d / "endpoints.json")
    x = end["code"]
    report = next((ROOT / x["receipt"]).parent.rglob("report.json"))
    raw = read(report)[row["task"]]
    assert raw["resolved"] == x["resolved"]
    status = raw["tests_status"]
    f, p = [status[k] for k in ("FAIL_TO_PASS", "PASS_TO_PASS")]
    events = chronology(ep)
    messages = [
        e
        for e in events
        if e["tool"] == "send_message"
        and e["who"] == "member_002"
        and e["recipient"] == "member_001"
    ]
    visible = [m["presented"] for m in messages if m["presented"] is not None]
    tests = [e for e in events if e["tool"] in TEST]
    signer = [e for e in tests if e["who"] == "member_001" and e["source"] == x["source_reference"]]
    owner = [
        e["at"]
        for e in events
        if e["who"] == "member_001"
        and e["tool"] in EDIT
        and e.get("path")
        and not re.search(r"(^|/)(testing|tests?|test_[^/]+|diag_[^/]+)(/|$)", e["path"])
    ]
    peer = [a for a in tests if a["who"] == "member_002"]
    hours = (read(d / "generation-status.json")["finished"] - read(d / "started.json")["time"]) / 60
    metrics = usage(records)
    assert metrics["tokens"] == row["new_tokens"] and metrics["nanoyuan"] == row["nanoyuan"]
    valid = row["status"] == "closed"
    work = row.get("work", {})
    info = dict(
        batch=batch,
        arm=row["arm"],
        task=row["task"],
        status=row["status"],
        termination=row["termination"],
        code=row["code"],
        delivery=row["delivery"],
        submitted=row["active_submit"] if valid else None,
        diagnostic_code=None if valid else x["resolved"],
        ftp_pass=len(f["success"]),
        ftp_fail=len(f["failure"]),
        ptp_pass=len(p["success"]),
        ptp_fail=len(p["failure"]),
        minutes=round(hours, 2),
        first_owner_source_edit=min(owner, default=None),
        first_peer_test=min((e["at"] for e in peer), default=None),
        first_peer_text=min(visible, default=None),
        messages=len(messages),
        matched=len(visible),
        peer_tests=len(peer),
        tests=len(tests),
        final_signer_tests=len(signer),
        final_signer_green=sum(e["passed"] is True for e in signer),
        matched_repeat_tokens=work.get("request_tokens_for_matched_actions"),
        **metrics,
    )
    return dict(
        summary=info,
        events=events,
        source=str(d.relative_to(ROOT)),
        scoring=str(report.relative_to(ROOT)),
        failed_targets=f["failure"],
        failed_regressions=p["failure"],
        code_patch=x.get("patch"),
        delivery_patch=end["delivery"].get("patch"),
        final_source=x["source_reference"],
        by_part=row.get("by_part"),
        decisions=row.get("coordination", {}).get("decisions", []),
    )


def main():
    OUT.mkdir(exist_ok=True)
    with sqlite3.connect((ROOT / PLAN["ledger"]).as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        bills = defaultdict(list)
        for r in db.execute("SELECT * FROM calls WHERE arm LIKE ?", (BASE + "-%",)):
            bills[r["arm"]].append(r)
    rows = []
    summary = {}
    for batch in [BASE, BASE + "-1"]:
        data = read(RUN / batch / "results.json")
        initial = usage(bills[batch + "-shared-opening"])
        groups = {}
        for arm in "ABC":
            calls = bills[batch + "-" + arm]
            groups[arm] = usage(calls)
            for row in data["rows"]:
                if row["arm"] != arm:
                    continue
                info = episode(row, batch, [v for v in calls if v["task"] == row["task"]])
                rows.append(info)
        actual = usage(
            [v for k in ["A", "B", "C", "shared-opening"] for v in bills[batch + "-" + k]]
        )
        assert actual["nanoyuan"] == data["batch_nanoyuan"]
        summary[batch] = dict(opening=initial, groups=groups, total=actual)
    assert len(rows) == 18
    # API failures may have no use record, so don't infer missing charges.
    (OUT / "records.json").write_text(
        json.dumps(dict(costs=summary, rows=rows), ensure_ascii=False, indent=2) + "\n"
    )
    with (OUT / "episodes.csv").open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(
            fp,
            fieldnames=list(dict.fromkeys(k for r in rows for k in r["summary"])),
            lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row["summary"])


if __name__ == "__main__":
    main()
