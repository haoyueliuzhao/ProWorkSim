"""Offline v339 audit. Keep original failures distinct from post-hoc continuations."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
from close_v338 import estimated, TOKENIZER_PATH
import json
import sys

from audit_v339 import audit, HOME, ROOT, lines, read

sys.path.insert(0, str(ROOT / "src"))
from proworksim_coding.coordination import normalize, dimensions
from proworksim_coding.worker import target

ART = ROOT / "artifacts/local-v339"
EXTRA = ROOT / "runs/local-v339r1"
EMPTY = sha256(b"").hexdigest()


def combine(items):
    return dict(sum((Counter(x) for x in items), Counter()))


def contents(message):
    c = message.get("content")
    return (
        c
        if isinstance(c, str)
        else "".join(o.get("text", "") for o in c or [] if isinstance(o, dict))
    )


def classify(raw, body):
    """Test semantics of a redundant KEEP payload without allowing any side effects."""
    if not isinstance(raw, dict) or raw.get("choice") != "KEEP":
        return None
    if set(raw) <= {"choice", "focus"}:
        return "bare"
    if raw.get("priority") not in (None, "none") or raw.get("retire"):
        return "schedule_or_retire"
    try:
        proposal = normalize(
            dict(raw, choice="CHANGE"), body["public_requirements"], body["eligible"], False
        )
    except (TypeError, KeyError, ValueError, AttributeError):
        return "malformed_or_incomplete"
    return (
        "same_graph"
        if dimensions(proposal["plan"]) == dimensions(body["organization"])
        else "different_graph"
    )


def replay(raw, data, opening):
    """Syntax-only sensitivity test. Never adds a person or assigns a job."""
    if classify(raw, data) == "same_graph":
        return "keep"
    cleaned = deepcopy(raw)
    try:
        if cleaned.get("choice") == "CHANGE":
            for p in cleaned["team"]:
                if p.get("after") == p["member"]:
                    del p["after"]
                if isinstance(p.get("contacts"), list):
                    p["contacts"] = [m for m in p["contacts"] if m != p["member"]]
        decision = normalize(cleaned, data["public_requirements"], data["eligible"], opening)
        if (
            decision.get("plan") == data["organization"]
            and not decision.get("priority")
            and not decision.get("retire")
        ):
            return "keep"
        return decision["status"]
    except (KeyError, TypeError, ValueError, AttributeError):
        return "invalid"


def read_decisions(row, refs, events):
    decisions = []
    for e in row["decisions"]:
        result = e["result"]
        if result.get("recovered"):
            continue
        attempts = []
        for meta in result["attempts"]:
            rsp, f = refs[meta["id"]]
            request = read(f.with_name("request.json"))
            data = json.loads(request["messages"][1]["content"])
            choice = rsp["choices"][0]
            calls = choice["message"].get("tool_calls") or []
            raw = None
            if len(calls) == 1:
                try:
                    raw = json.loads(calls[0]["function"]["arguments"])
                except (ValueError, TypeError):
                    pass
            if not isinstance(raw, dict):
                raw = {}
            error = meta.get("error")
            members = raw.get("team")
            team = [p for p in members if isinstance(p, dict)] if isinstance(members, list) else []
            marks = []
            if any(
                p.get("member") in (p.get("contacts") or [])
                for p in team
                if isinstance(p.get("contacts"), list)
            ):
                marks.append("self_contact")
            if any(p.get("member") and p["member"] == p.get("after") for p in team):
                marks.append("self_wait")
            if raw.get("integrator") and raw["integrator"] not in [p.get("member") for p in team]:
                marks.append("absent_integrator")
            if members and len(set(str(p.get("member")) for p in team)) < len(team):
                marks.append("duplicate_member")
            u = rsp["usage"]
            attempts.append(
                dict(
                    response=meta["id"],
                    choice=raw.get("choice"),
                    focus=raw.get("focus"),
                    error=error,
                    keep_payload=classify(raw, data),
                    offline=replay(raw, data, e["opening"])
                    if len(calls) == 1
                    and calls[0]["function"]["name"] == "organization"
                    and choice["finish_reason"] != "length"
                    else "invalid",
                    requirement_links={k: v["reports"] for k, v in data["obligations"].items()},
                    previous_candidate_supplied="previous_candidate" in data,
                    body_id_count=sum(bool(x["requirement_id"]) for x in data["shared_evidence"]),
                    markers=marks,
                    tokens=u["total_tokens"],
                    output=u["completion_tokens"],
                    reasoning=(u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
                    finish_reason=choice["finish_reason"],
                    feedback=data.get("validation_feedback"),
                    evidence_ids=[x["finding_id"] for x in data["shared_evidence"]],
                    unconfirmed=all(
                        x["satisfaction"] == "unconfirmed" for x in data["obligations"].values()
                    ),
                )
            )
        decisions.append(
            dict(
                cycle=e["cycle"],
                opening=e["opening"],
                signals=e["signals"],
                replay_status=next(
                    (a["offline"] for a in attempts if a["offline"] != "invalid"), "invalid"
                ),
                status=result["status"],
                focus=result.get("focus"),
                dimensions=e["dimensions"],
                attempts=attempts,
                tokens=sum(a["tokens"] for a in attempts),
            )
        )
    changes = [
        e
        for e in events
        if e["kind"] == "organization" and not e["opening"] and e["result"]["status"] == "change"
    ]
    windows = []
    for i, e in enumerate(changes):
        before = [
            b for b in events if b["cycle"] <= e["cycle"] and b is not e and b.get("active_plan")
        ][-1]
        new = e["active_plan"]
        end = changes[i + 1] if i + 1 < len(changes) else events[-1]
        inside = [a for a in events if e["cycle"] < a["cycle"] <= end["cycle"]]
        steps = [s for s in inside if s["kind"] == "step"]
        windows.append(
            dict(
                cycle=e["cycle"],
                until=end["cycle"],
                before=before["active_plan"],
                after=new,
                priority=e["result"].get("priority"),
                dimensions=e["dimensions"],
                next_window_cost_including_next_assessment=end["used"] - e["used"],
                steps=Counter(x["member"] for x in steps),
                changed_steps=[
                    [x["cycle"], x["member"]] for x in steps if x["before"] != x["after"]
                ],
                shares=[s["id"] for s in inside if s["kind"] == "share"],
                remaining=5000000 - e["used"],
            )
        )
    return decisions, windows


def branch(task, arm, root):
    row = audit(task, arm, {}, True, root)
    folder = root / "generation" / arm / task
    events = list(lines(folder / "events.jsonl"))
    end = read(folder / "terminal.json") or {}
    if not end:
        assert arm == "O" and row["opening_status"] == "invalid" and not row["steps"]
        row["status"] = "invalid_opening"
    else:
        assert row["status"] == "graded"
        assert (
            sha256(
                read(folder / "prediction.json")["model_patch"].encode("utf-8", "surrogateescape")
            ).hexdigest()
            == end["digest"]
        )
    first_final = next(
        (
            [e.get("cycle"), e["used"]]
            for e in events
            if e["kind"] == "step"
            and e["member"] == end.get("member")
            and e["after"] == end.get("tree")
        ),
        None,
    )
    refs = {}
    estimates = Counter()
    costs = Counter()
    tool_counts = Counter()
    for f in sorted(folder.glob("calls/*/*/response.json")):
        rsp = read(f)
        refs[rsp["id"]] = rsp, f
        req = read(f.with_name("request.json"))
        names = [t["function"]["name"] for t in req.get("tools", [])]
        kind = (
            "osa"
            if f.parents[1].name == "OSA"
            else ("brief" if names == ["record_analysis"] else ("worker" if names else "summary"))
        )
        costs[kind] += rsp["usage"]["total_tokens"]
        if kind == "worker":
            for msg in req["messages"]:
                if msg["role"] == "user":
                    chunks = msg["content"]
                    for t in (
                        [chunks] if isinstance(chunks, str) else [v.get("text", "") for v in chunks]
                    ):
                        for prefix, key in [
                            ("[Finding ", "received"),
                            ("CURRENT ORGANIZATION", "current_view"),
                            ("Your own provisional", "private_replay"),
                        ]:
                            if t.startswith(prefix):
                                estimates[key] += estimated(t)
                if msg["role"] == "assistant":
                    for call in msg.get("tool_calls") or []:
                        if call["function"]["name"] == "share":
                            estimates["sender_replay"] += estimated(call["function"]["arguments"])
                if msg["role"] == "tool" and contents(msg).startswith(
                    ("Queued for ", "No delivery.", "Error validating tool 'share'")
                ):
                    estimates["receipt"] += estimated(contents(msg))
            for call in rsp["choices"][0]["message"].get("tool_calls") or []:
                if call["function"]["name"] == "share":
                    estimates["sender_output"] += estimated(call["function"]["arguments"])
            tool_counts.update(
                x["function"]["name"] for x in rsp["choices"][0]["message"].get("tool_calls") or []
            )
    assert sum(costs.values()) == row["usage"]["total_tokens"]
    decisions, changes = read_decisions(row, refs, events)
    reports = []
    for e in events:
        if e["kind"] != "share":
            continue
        fid = e["id"]
        digest = e.get("digest")
        if digest:
            assert (
                sha256((folder / "patches" / (digest + ".diff")).read_bytes()).hexdigest() == digest
            )
        reports.append(
            dict(
                id=fid,
                cycle=e["cycle"],
                sender=e["author"],
                recipient=e["recipient"],
                mode=e["mode"],
                version=e["version"],
                snapshot=digest,
                nonempty=bool(digest and digest != EMPTY),
                same_as_export=bool(digest and digest != EMPTY and digest == end["digest"]),
                first_input_cycle=None,
                logged_delivery=next(
                    x["report"]["delivery_status"] for x in row["review"] if x["id"] == fid
                ),
                fragment=f"[Finding {fid} from {e['author']}, source tree {e['tree']}] Peer claim, check before use. "
                + e["message"],
                fields=sorted(e["details"]),
                reply_to=e["details"].get("reply_to"),
                requirement=e["details"].get("requirement"),
                disposition=e["details"].get("disposition"),
            )
        )
    failed = []
    for e in row["timeline"]:
        if arm == "S":
            break
        for rid in e["responses"]:
            rsp, f = refs[rid]
            req = read(f.with_name("request.json"))
            if not req.get("tools"):
                continue
            texts = [contents(m) for m in req["messages"] if m["role"] == "user"]
            for report in reports:
                if (
                    report["recipient"] == e["member"]
                    and report["first_input_cycle"] is None
                    and e["cycle"] > report["cycle"]
                    and any(report["fragment"] in s for s in texts)
                ):
                    report["first_input_cycle"] = e["cycle"]
            for call in rsp["choices"][0]["message"].get("tool_calls") or []:
                fn = call["function"]
                if fn["name"] != "share":
                    continue
                a = json.loads(fn["arguments"])
                direct = json.loads(texts[-1].splitlines()[2])["direct"]
                dest = target(a.get("recipient"), direct)
                if not any(
                    r["sender"] == e["member"]
                    and r["cycle"] == e["cycle"]
                    and r["mode"] == "explicit"
                    and r["recipient"] == dest
                    and r["fragment"].endswith(a.get("message", ""))
                    for r in reports
                ):
                    failed.append(
                        dict(
                            cycle=e["cycle"],
                            member=e["member"],
                            recipient=a.get("recipient"),
                            direct=direct,
                            keys=sorted(a),
                            id=rid,
                        )
                    )
    for r in reports:
        r.pop("fragment")
    assert len(failed) + row["sent"] == row["attempts"]
    extra = root == EXTRA
    return dict(
        task=task,
        arm=arm,
        supplement=extra,
        **{
            k: row[k]
            for k in (
                "status",
                "termination",
                "resolved",
                "correct_delivery",
                "tests",
                "inherited_charged_in_main",
                "usage",
                "spent",
                "calls",
                "initial",
                "steps",
                "independent",
                "attempts",
                "sent",
                "presented",
                "checked_requests",
                "inconsistent_requests",
                "channel_requests",
            )
        },
        first_final=first_final,
        estimated_text=estimates,
        costs=costs,
        tools=tool_counts,
        decisions=decisions,
        windows=changes,
        findings=reports,
        failed_sends=failed,
        explicit_finish=any(
            a["tool"] == "finish"
            for step in row["timeline"]
            if step["member"] == end.get("member")
            for a in step["actions"]
        ),
        signer=end.get("member"),
        digest=end.get("digest"),
        signer_edits=[
            s["cycle"] for s in row["timeline"] if s["member"] == end.get("member") and s["changed"]
        ],
    )


def decision_summary(ds):
    a = [x for d in ds for x in d["attempts"]]
    final = [d["attempts"][-1] for d in ds if d["status"] == "invalid"]
    return dict(
        decisions=len(ds),
        offline=Counter(d["replay_status"] for d in ds),
        offline_transition=Counter(d["status"] + "->" + d["replay_status"] for d in ds),
        with_findings=sum(bool(d["attempts"][0]["evidence_ids"]) for d in ds),
        linked_requirements=sum(
            bool(v) for d in ds for v in d["attempts"][0]["requirement_links"].values()
        ),
        fully_unconfirmed=sum(d["attempts"][0]["unconfirmed"] for d in ds),
        outcomes=Counter(d["status"] for d in ds),
        calls=len(a),
        first_pass=sum(not x["attempts"][0]["error"] for x in ds),
        first_choice=Counter(str(d["attempts"][0]["choice"]) for d in ds),
        corrected=sum(len(d["attempts"]) > 1 and d["status"] != "invalid" for d in ds),
        first_keep_to_change=sum(
            d["attempts"][0]["choice"] == "KEEP" and d["status"] == "change" for d in ds
        ),
        final_errors=Counter(x["error"] for x in final),
        all_errors=Counter(x["error"] for x in a if x["error"]),
        keep_extra=Counter(x["keep_payload"] for x in a if x["error"] == "KEEP has no plan fields"),
        final_keep_extra=Counter(
            x["keep_payload"] for x in final if x["error"] == "KEEP has no plan fields"
        ),
        flags=Counter(mark for x in a for mark in x["markers"]),
        finish=Counter(x["finish_reason"] for x in a),
        total=sum(x["tokens"] for x in a),
        output=sum(x["output"] for x in a),
        reasoning=sum(x["reasoning"] or 0 for x in a),
        invalid_tokens=sum(d["tokens"] for d in ds if d["status"] == "invalid"),
        invalid_output=sum(
            x["output"] for d in ds if d["status"] == "invalid" for x in d["attempts"]
        ),
        signals=Counter(s for d in ds for s in d["signals"]),
        dimensions=Counter(k for d in ds if d["status"] == "change" for k in d["dimensions"]),
    )


def group(rows):
    msgs = [m for r in rows for m in r["findings"] if m["mode"] == "explicit"]
    return dict(
        count=len(rows),
        correct=sum(x["correct_delivery"] is True for x in rows),
        correct_with_explicit_finish=sum(
            x["correct_delivery"] is True and x["explicit_finish"] for x in rows
        ),
        finished=sum(r["termination"] == "finished" for r in rows),
        usage=combine(r["usage"] for r in rows),
        estimated_text=combine(r["estimated_text"] for r in rows),
        costs=combine(r["costs"] for r in rows),
        tools=combine(r["tools"] for r in rows),
        calls=sum(sum(r["calls"].values()) for r in rows),
        briefs=combine(r["independent"] for r in rows),
        checked=sum(r["checked_requests"] for r in rows),
        mismatches=sum(len(r["inconsistent_requests"]) for r in rows),
        sent=len(msgs),
        logged=sum(r["presented"] for r in rows),
        seen=sum(m["first_input_cycle"] is not None for m in msgs),
        failed=sum(len(r["failed_sends"]) for r in rows),
        empty_attachments=sum(m["snapshot"] == EMPTY for m in msgs),
        nonempty_attachments=sum(m["nonempty"] for m in msgs),
        fields=Counter(k for m in msgs for k in m["fields"]),
    )


if __name__ == "__main__":
    plan = read(ART / "protocol.json")
    rows = [branch(t, a, HOME) for t, a in plan["jobs"]] + [
        branch(t, "O", EXTRA) for t in read(EXTRA / "admitted.json")
    ]
    o = [r for r in rows if r["arm"] == "O"]
    stats = {
        a: group([r for r in rows if r["arm"] == a and not r["supplement"]])
        for a in ("S", "K", "O", "K0")
    }
    stats["supplement"] = group([r for r in o if r["supplement"]])
    stats["K_paired"] = group(
        [r for r in rows if r["task"] in plan["diagnostics"] and r["arm"] == "K"]
    )
    decisions = {
        k: decision_summary(
            [
                d
                for r in o
                for d in r["decisions"]
                if d["opening"] == opening and (supp is None or supp == r["supplement"])
            ]
        )
        for k, opening, supp in (
            ("opening", True, False),
            ("original_mid", False, False),
            ("supplement_mid", False, True),
            ("all_mid", False, None),
        )
    }
    assert sum(r["usage"]["total_tokens"] for r in o if not r["termination"]) == sum(
        r["inherited_charged_in_main"] for r in o
    )
    print(
        json.dumps(
            dict(
                tokenizer_sha256=sha256(TOKENIZER_PATH.read_bytes()).hexdigest(),
                groups=stats,
                decisions=decisions,
                branches=rows,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
