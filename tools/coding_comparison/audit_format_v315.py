"""Read-only analysis of v315 OSA replies. A projected prefix is never an executable decision."""

import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/osa-team-v315"
RUN = ROOT / "runs/coding-baselines-25-20261130/generation/osa-team-v315/D"
KEYS = {"choice", "gap", "review"}


def read(p):
    return json.loads(p.read_bytes())


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate field")
    return dict(pairs)


def classify(y, tool):
    c = y["choices"][0]
    calls = c["message"].get("tool_calls") or []
    if not calls:
        return dict(
            error="text_instead_of_tool",
            pseudo_tool="<tool_call>" in (c["message"].get("content") or ""),
        )
    assert len(calls) == 1 and calls[0]["function"]["name"] == tool["name"]
    s = calls[0]["function"]["arguments"]
    params = tool["parameters"]
    assert set(params["required"]) == KEYS and params["properties"]["audit_reason"] == {
        "type": "object"
    }
    try:
        body = json.loads(s, object_pairs_hook=unique)
        reason = type(body.pop("audit_reason", None)).__name__
        error = None
    except json.JSONDecodeError as exc:
        # Only measure completed fields preceding the first parsing fault.
        # Never extract a decision from the free-text tail or run any graph operations.
        assert exc.msg == "Expecting value" and re.search(r'"audit_reason"\s*:\s*$', s[: exc.pos])
        before = s[: exc.pos].rsplit(",", 1)
        if len(before) != 2:
            return dict(error="bare_audit_reason", reason_first=True)
        body = json.loads(before[0] + "}", object_pairs_hook=unique)
        error = "bare_audit_reason"
        reason = "not_json"
    if set(body) != KEYS:
        return dict(error=error or "missing_or_extra_fields")
    wrong = [k for k, v in body.items() if v not in params["properties"][k]["enum"]]
    if wrong:
        return dict(error=error or "enum", wrong=wrong)
    key = body["choice"]
    return dict(
        error=error,
        reason_type=reason,
        diagnostic_choice=key,
        route=key if key in ("KEEP", "ABSTAIN") else "CHANGE",
    )


def metrics(calls):
    return dict(
        calls=len(calls),
        tokens=sum(c["tokens"] for c in calls),
        nanoyuan=sum(c["nanoyuan"] for c in calls),
    )


def audit():
    p = read(OUT / "protocol.json")
    paths = sorted(RUN.glob("*/episode/decisions/*/decision.json"))
    with sqlite3.connect((ROOT / p["ledger"]).as_uri() + "?mode=ro", uri=True) as db:
        bill = {
            rid: (n, y)
            for rid, n, y in db.execute(
                "SELECT id,tokens,amount FROM calls WHERE arm=? and status='settled'",
                (p["version"] + "-D",),
            )
        }
    calls = defaultdict(dict)
    inputs = {}
    for f in RUN.glob("*/episode/osa-api/*/http_request.raw"):
        target = f.parent / "http_response.raw"
        if not target.exists() or not target.stat().st_size:
            continue
        w = read(f)
        u = json.loads(w["messages"][-1]["content"])
        key = f.parts[-5], u["project"]["trigger"]["step"]
        phase = int("repair" in u)
        rid = read(f.parent / "request.json")["physical_id"]
        if rid not in bill:
            continue
        reply = read(target)
        assert len(w["tools"]) == 1 and len(w["messages"]) == 2 and phase not in calls[key]
        tokens, cost = bill[rid]
        assert tokens == reply["usage"]["total_tokens"]
        tool = w["tools"][0]["function"]
        a = classify(reply, tool)
        assert w["max_tokens"] == 2048 and w["tool_choice"] == "auto" and not tool.get("strict")
        tool_calls = reply["choices"][0]["message"].get("tool_calls") or []
        a["contains_reason_field"] = bool(
            tool_calls and re.search(r'"audit_reason"\s*:', tool_calls[0]["function"]["arguments"])
        )
        calls[key][phase] = dict(
            **a,
            request=f.parent.name,
            tokens=tokens,
            nanoyuan=cost,
            finish=reply["choices"][0]["finish_reason"],
            output=reply["usage"]["completion_tokens"],
        )
        inputs[key, phase] = (
            w["messages"][0],
            w["tools"],
            {k: v for k, v in u.items() if k != "repair"},
        )
    rows = []
    for f in paths:
        r = read(f)
        task, step = f.parts[-5], r["opportunity"]
        key = task, step
        attempts = [v for _, v in sorted(calls[key].items())]
        row = dict(task=task, step=step, status=r["status"], attempts=attempts)
        rows.append(row)
        if not attempts:
            assert (
                r["status"] == "unassessed_budget"
                or read(f.parent / "assessment.json")[0]["phase"] == "no_feasible_change"
            )
            continue
        trace = read(f.parent / "assessment.json")
        assert sum(a["tokens"] for a in attempts) == r["tokens"]
        assert all(bool(a["error"]) == ("error" in trace[i]) for i, a in enumerate(attempts))
        if len(attempts) > 1:
            row["same_retry_input_except_repair"] = inputs[key, 0] == inputs[key, 1]
            if all("diagnostic_choice" in a for a in attempts):
                row["same_choice"] = (
                    attempts[0]["diagnostic_choice"] == attempts[1]["diagnostic_choice"]
                )
        if r["status"] == "invalid_decision":
            assert not r["completed"] and r["version_before"] == r["version_after"]
            assert len(attempts) == 2 and all(a["error"] for a in attempts)
        else:
            assert attempts[-1].get("route") == r["status"]
    used = [r for r in rows if r["attempts"]]
    all_calls = [a for r in used for a in r["attempts"]]
    retry = [r for r in used if len(r["attempts"]) == 2]
    invalid = [r for r in used if r["status"] == "invalid_decision"]

    def attempts(rset):
        return [a for r in rset for a in r["attempts"]]

    def by_route(rset):
        return dict(Counter(r["attempts"][0].get("route", "not_measurable") for r in rset))

    groups = {}
    for t in p["pilot"]:
        sub = [r for r in used if r["task"] == t]
        groups[t] = dict(
            assessments=len(sub),
            retry=sum(len(r["attempts"]) == 2 for r in sub),
            outcome=dict(Counter(r["status"] for r in sub)),
        )
    assert len(all_calls) == sum(map(len, calls.values()))
    result = dict(
        calls_with_reason_field=sum(a["contains_reason_field"] for a in all_calls),
        successful_retry_with_changed_choice=sum(
            r.get("same_choice") is False and r["status"] != "invalid_decision" for r in retry
        ),
        terminal_records=sum((RUN / t / "generation-status.json").exists() for t in p["pilot"]),
        total_opportunities=len(rows),
        model_opportunities=len(used),
        statuses=dict(Counter(r["status"] for r in rows)),
        model_statuses=dict(Counter(r["status"] for r in used)),
        by_task=groups,
        first_errors=dict(Counter(r["attempts"][0]["error"] or "valid" for r in used)),
        retry_errors=dict(Counter(r["attempts"][1]["error"] or "valid" for r in retry)),
        retry_same_input=sum(r["same_retry_input_except_repair"] for r in retry),
        invalid_error_paths=dict(
            Counter(" / ".join(a["error"] for a in r["attempts"]) for r in invalid)
        ),
        reason_valid_calls=dict(Counter(a["reason_type"] for a in all_calls if not a["error"])),
        max_output=max(a["output"] for a in all_calls),
        finish=dict(Counter(a["finish"] for a in all_calls)),
        prefix_only_on_invalid=by_route(invalid),
        prefix_only_on_all_bare=dict(
            Counter(
                a.get("route", "not_measurable")
                for a in all_calls
                if a["error"] == "bare_audit_reason"
            )
        ),
        retry_choice_agreement=dict(Counter(str(r.get("same_choice")) for r in retry)),
        invalid_retry_agreement=dict(Counter(str(r.get("same_choice")) for r in invalid)),
        retry_switches=dict(
            Counter(
                " -> ".join(a.get("route", "unknown") for a in r["attempts"])
                for r in retry
                if r.get("same_choice") is False
            )
        ),
        no_tool_text_tag=sum(a.get("pseudo_tool", False) for a in all_calls),
        costs=dict(
            assessed_calls=metrics(all_calls),
            repair_only=metrics([r["attempts"][1] for r in retry]),
            failed_opportunities=metrics(attempts(invalid)),
            invalid_calls=metrics([a for a in all_calls if a["error"]]),
        ),
        scope="Completed D decision logs only. Prefixes are descriptive and never substituted for real decisions. Cost categories overlap.",
    )
    return dict(summary=result, rows=rows)


if __name__ == "__main__":
    report = audit()
    if sys.argv[1:] == ["save"]:
        assert report["summary"]["terminal_records"] == 12
        (OUT / "decision-format-audit.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        )
    print(json.dumps(report["summary"], ensure_ascii=False))
