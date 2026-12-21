"""Offline v351 closeout audit. Source records remain read-only. No assistant text exported."""

from collections import Counter
from pathlib import Path
import hashlib
import json

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "runs/local-v351"
ART = ROOT / "artifacts/local-v351"
OUT = ROOT / "artifacts/local-v351-review"


def read(path):
    return json.loads(path.read_bytes())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def trace(folder, seed, seen):
    counts = Counter()
    records = {}
    for file in folder.glob("calls/*/*/response.json"):
        v = read(file)
        who = file.parts[-3]
        u = v["usage"]
        assert (
            v["id"] not in seen and u["total_tokens"] == u["completion_tokens"] + u["prompt_tokens"]
        )
        seen.add(v["id"])
        request = read(file.with_name("request.json"))
        assert request["seed"] == seed and request["chat_template_kwargs"]["enable_thinking"]
        counts.update(
            requests=1,
            tokens=u["total_tokens"],
            input=u["prompt_tokens"],
            output=u["completion_tokens"],
            cache=(u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
            reasoning=(u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0,
        )
        kind = "osa" if who == "OSA" else "worker" if request.get("tools") else "summary"
        counts[kind] += u["total_tokens"]
        counts["n_" + kind] += 1
        record = dict(
            actor=who,
            kind=kind,
            length=v["choices"][0]["finish_reason"] == "length",
            tokens=u["total_tokens"],
        )
        if kind == "osa":
            call = v["choices"][0]["message"].get("tool_calls") or []
            record.update(attempted=call[0]["function"]["name"] if call else None)
        elif kind == "worker":
            last = request["messages"][-1]["content"]
            state = json.loads(last.split("\n", 3)[2])
            record.update(
                phase=state["coordination"]["phase"],
                focus=[x["id"] for x in state["coordination"].get("selected_events", [])],
                left=state["coordination"]["remaining_team_tokens"],
                finish=any(
                    c["function"]["name"] == "finish"
                    for c in v["choices"][0]["message"].get("tool_calls") or []
                ),
            )
        records[v["id"]] = record
    return counts, records


def cause(e, b):
    reason = e.get("reason", "")
    if e["status"] != "invalid":
        return None
    if b["length"]:
        return "length"
    for prefix, k in [
        ("missing [", "fields"),
        ("contacts", "contacts_or_scope"),
        ("needs", "dependency"),
        ("cyclic", "cycle"),
        ("deliver_to", "destination"),
        ("invalid package", "package"),
        ("duplicate or paused", "membership"),
        ("focus_events", "reference"),
        ("no structural", "no_change"),
        ("choose a listed", "angle"),
        ("team must", "team_type"),
        ("duplicate question", "question"),
    ]:
        if reason.startswith(prefix):
            return k
    return "other"


def run():
    manifest = read(ART / "protocol.json")
    assert all(digest(ROOT / p) == h for p, h in manifest["files"].items())
    fresh = {x["instance_id"] for x in read(ART / "panel.json")["rows"] if not x["historical_id"]}
    starts = {}
    seen = set()
    physical = Counter()
    out = []
    for iid, a in manifest["jobs"]:
        seed = 319 if a.endswith("2") else 318
        d = RUN / "generation" / a / iid
        task = read(d / "arm.json")
        terminal = read(d / "terminal.json")
        t = read(d / "timeline.json")
        org = read(d / "organization.json")
        score = RUN / "scores" / a / iid
        grade = read(score / "score.json")
        assert task["seed"] == seed
        usage, calls = trace(d, seed, seen)
        physical.update(usage)
        assert task["physical_worker_branch"] == usage["tokens"]
        if task["opening"]:
            f = RUN / "opening" / str(seed) / iid
            key = seed, iid
            if key not in starts:
                starts[key] = trace(f, seed, seen)
                physical.update(starts[key][0])
            c, recs = starts[key]
            usage.update(c)
            calls.update(recs)
            point = read(f / "boundary.json")
            assert (
                digest(f / "boundary.json") == task["opening"]["hash"]
                and point["remaining"] == 5000000 - c["tokens"]
            )
            assert t[: len(point["timeline"]["events"])] == point["timeline"]["events"]
        assert (
            usage["tokens"]
            == task["logical"]
            == terminal["tokens"]
            == sum(e.get("tokens", 0) for e in t if e["event_type"] in ("assessment", "action"))
        )

        def events(k):
            return [e for e in t if e["event_type"] == k]

        assert {e["request"] for e in events("assessment")} | {
            v for e in events("action") for v in e["requests"]
        } == set(calls)
        start = events("resume")[0]["event_id"]
        reg = org["registry"]
        lead = reg["export_owner"]
        assert reg["export_tree"] == terminal["tree"]
        actions = events("action")
        end = terminal["tree"]
        # Last uninterrupted suffix on the exported tree, never presume that an earlier draft passed.
        edits = [x for x in events("produced") if x["actor"] == lead]
        last = edits[-1]["source_event"] if edits and edits[-1]["project_version"] == end else None
        checks = events("check_result")

        def post(e):
            return last is not None and e["event_id"] > last

        def okcheck(x):
            return (
                x.get("tests")
                and x["status"] in ("passed", "failed")
                and x["project_version"] == end
            )

        def tail_cost(m=None):
            return sum(
                e["tokens"]
                for e in t
                if post(e)
                and e["event_type"] in ("assessment", "action")
                and (not m or m == e["actor"])
            )

        opening = events("opening")[0]["graph"]
        reviews = events("review")
        choices = []
        for e in events("assessment"):
            b = calls[e["request"]]
            dec = e.get("decision", {})
            choices.append(
                dict(
                    event=e["event_id"],
                    opening=e["event_id"] < start,
                    attempt=e["attempt"],
                    action=dec.get("action", "invalid"),
                    requested=b["attempted"],
                    reason=e.get("reason"),
                    category=cause(e, b),
                    tokens=b["tokens"],
                    dims=dec.get("dims", []),
                    priority=dec.get("order", []),
                    focus=dec.get("focus_events", []),
                )
            )
        active = {
            e["source_event"]: e["event_id"]
            for e in events("transition")
            if e["status"] == "ACTIVE"
        }
        delivered = {x["source_event"]: x["event_id"] for x in events("mismatch_end")}
        changes = []
        prior_members = {p["member"] for p in opening["team"]}
        trace_new = sum(
            v["tokens"] for v in calls.values() if v["actor"] not in prior_members | {"OSA"}
        )
        production = {
            p: [
                (u["created"], u["author"])
                for u in reg["items"].values()
                if u["files"].get(p) == blob
            ]
            for p, blob in reg["current_files"].get(lead, {}).items()
        }
        saved = read(d / "boundary.json") if (d / "boundary.json").exists() else None
        first_point = (
            dict(
                dims=saved["decision"]["dims"],
                remaining=saved["remaining"],
                at=saved["timeline"]["events"][-1]["event_id"],
            )
            if saved
            else None
        )
        for e in events("proposal"):
            if not set(e["structural"]) - {"D7"}:
                continue
            k = e["event_id"]
            review = next(x for x in reversed(reviews) if x["event_id"] < k)
            old = next((x["graph"] for x in reversed(changes) if x["event"] < k), opening)
            prior = {p["member"] for p in old["team"]}
            new = {p["member"] for p in e["graph"]["team"]}
            changes.append(
                dict(
                    event=k,
                    active=active.get(k),
                    dims=e["structural"],
                    after_final=post(e),
                    graph=e["graph"],
                    added=sorted(new - prior),
                    review=review["event_id"],
                    evidence=review["evidence"],
                    gaps=review["gaps"],
                    disappeared={gap: delivered.get(ix) for gap, ix in review["gaps"].items()},
                )
            )
        context = events("context_presented")
        links = []
        for name, x in reg["receipts"].items():
            item = reg["items"][x["artifact"]]
            sent = t[x["sent"] - 1]
            links.append(
                dict(
                    id=name,
                    by=x["author"],
                    to=x["recipient"],
                    files=list(item["files"]),
                    explicit=sent.get("mode") == "explicit",
                    sent=x["sent"],
                    seen=x["seen"],
                    file_seen=x["file_seen"],
                    declared=x["reported_use"],
                    applied=x["applied"],
                    integrated=x["integrated"],
                    retained=x["files_in_export"],
                    tested=x["tested_on_export"],
                    earlier_inbound=any(
                        q["event_id"] < x["sent"] and q["actor"] == x["author"]
                        for q in events("presented") + events("attachment_presented")
                    ),
                    reviews=[q["event_id"] for q in reviews if name in q["evidence"]],
                )
            )
        issue = read(d / "prediction.json")["model_patch"]
        assert (
            hashlib.sha256(issue.encode("utf-8", "surrogateescape")).hexdigest()
            == terminal["digest"]
        )
        reports = list(score.rglob("report.json"))
        report = read(reports[0])[iid] if reports else {}
        if report and grade["resolved"] is not None:
            assert report["resolved"] == grade["resolved"]
        out.append(
            dict(
                task=iid,
                arm=a,
                seed=seed,
                new_member_tokens=trace_new,
                file_matches=production,
                first_point=first_point,
                fresh=iid in fresh,
                opening=opening,
                opening_hash=task["opening"].get("hash"),
                fallback=bool(events("opening_fallback")),
                usage=usage,
                logical_seconds=task["seconds_after_fork"] + task["opening"].get("seconds", 0),
                code=grade["resolved"],
                correct=bool(grade["resolved"] and terminal["finished"])
                if grade["resolved"] is not None
                else None,
                grade_flags={k: v for k, v in report.items() if k != "tests_status"},
                failed_targets=report.get("tests_status", {})
                .get("FAIL_TO_PASS", {})
                .get("failure", []),
                termination=terminal["termination"],
                explicit=terminal["explicit_finish"],
                digest=terminal["digest"],
                empty=not issue.strip(),
                final_files=list(reg["current_files"].get(lead, {})),
                lead=lead,
                final_action=last,
                tail_tokens=tail_cost(),
                lead_tail_tokens=tail_cost(lead),
                tail_actions=Counter(
                    q for e in actions if post(e) and e["actor"] == lead for q in e["tools"]
                ),
                lead_finish_requested=sum(
                    v.get("finish", False) for v in calls.values() if v["actor"] == lead
                ),
                finish_windows=[e["event_id"] for e in events("finish_window")],
                by_actor=Counter(
                    {
                        m: sum(v["tokens"] for v in calls.values() if v["actor"] == m)
                        for m in {v["actor"] for v in calls.values()}
                    }
                ),
                checks=Counter(x["status"] for x in checks),
                tail_checks=Counter(x["status"] for x in checks if post(x) and okcheck(x)),
                last_worker_budget={
                    m: [calls[x["request"]]["left"] for x in context if x["actor"] == m][-1]
                    for m in {x["actor"] for x in context}
                },
                contexts=Counter(x["status"] for x in context),
                private_with_mail=sum(
                    bool(x["mail"]) for x in context if x["status"] == "independent"
                ),
                focus_shown=sum(bool(x["focus"]) for x in context),
                links=links,
                changes=changes,
                resize=len(list(d.glob("calls/*/*/resize.json"))),
                reviews=len(reviews),
                no_evidence_reviews=sum(not x["evidence"] for x in reviews),
                decisions=choices,
            )
        )
    assert len(starts) == 18 and len(out) == 72
    OUT.mkdir(exist_ok=True)
    (OUT / "audit.json").write_text(
        json.dumps(dict(physical=physical, rows=out), ensure_ascii=False, indent=2) + "\n"
    )
    print(physical)


if __name__ == "__main__":
    run()
