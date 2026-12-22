"""Audit recorded v356.5 runs without invoking the workers or mutating their histories."""

import csv
import json
import re
from collections import Counter
from pathlib import Path
from audit_v353_final import production

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts/local-v3565-audit"
RUN = Path("runs/local-v356r5")


def read(p):
    return json.loads(p.read_bytes())


def save(stem, rows):
    with (OUT / (stem + ".csv")).open("w") as f:
        w = csv.DictWriter(
            f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)), lineterminator="\n"
        )
        w.writeheader()
        w.writerows(rows)


def receipt(text):
    if "Private checkpoint saved." in text:
        return "saved"
    if "Use a presented finding" in text:
        return "reject_decision"
    if "Not recorded. Select" in text:
        return "reject_source"
    if "Before peer access" in text:
        return "reject_phase"
    if "Provide expected behavior" in text:
        return "reject_fields"
    if "validation error" in text.lower():
        return "sdk_validation"
    return "other"


def audit_calls(d, ev, ident):
    by_request = {r: e for e in ev if e["event_type"] == "action" for r in e["requests"]}
    recorded = {
        e["action"]: e for e in ev if e["event_type"] in ("initial_assessment", "assessment_note")
    }
    feedback = {}
    calls = []
    for f in sorted(d.glob("calls/*/*/response.json")):
        actor = f.parents[1].name
        r = read(f)
        choice = r["choices"][0]
        tools = choice["message"].get("tool_calls") or []
        if actor == "OSA":
            continue
        req = read(f.with_name("request.json"))
        for m in req["messages"]:
            if m["role"] == "tool" and m.get("name") == "record_evidence":
                key = (actor, m["tool_call_id"])
                if key not in feedback:
                    feedback[key] = receipt(str(m["content"]))
        for j, t in enumerate(tools):
            if t["function"]["name"] != "record_evidence":
                continue
            a = by_request.get(r["id"], {})
            event = a.get("event_id")
            state = json.loads(req["messages"][-1]["content"].split("\n", 3)[2])
            schema = next(
                (
                    u["function"]["parameters"]
                    for u in req["tools"]
                    if u["function"]["name"] == "record_evidence"
                ),
                {},
            )
            opt = schema.get("properties", {})
            try:
                args = json.loads(t["function"]["arguments"])
            except ValueError:
                args = {}
            if not isinstance(args, dict):
                args = {}
            fid = str(args.get("finding") or "")
            ref = re.match(r"^([FR]\d+)\b", fid)
            prefix = ref.group(1) if ref else ""
            src = args.get("source")
            issues = []
            if args.keys() - opt.keys():
                issues.append("extra")
            if not schema:
                issues.append("hidden")
            if src not in opt.get("source", {}).get("enum", []):
                issues.append("source")
            follow = bool(fid or args.get("decision") or args.get("changed") is not None)
            if follow:
                if not re.fullmatch("[FR][0-9]+", fid):
                    issues.append("format" if fid else "missing_id")
                if args.get("decision") not in ("adopt", "reject", "confirm", "defer"):
                    issues.append("decision")
                if not isinstance(args.get("changed"), bool):
                    issues.append("changed")
                if not str(args.get("observation") or "").strip():
                    issues.append("observation")
            allowed = {
                x["target"]
                for x in ev
                if x["event_type"] in ("presented", "attachment_presented")
                and x["actor"] == actor
                and x["event_id"] < (event or 0)
            }
            allowed.update("R" + str(x["id"]) for x in state.get("version_reviews", []))
            if prefix and prefix not in allowed:
                issues.append("unconfirmed_id")
            if prefix and issues == ["format"] and prefix in allowed:
                # Diagnostic only: keep all other fields and require the real request schema.
                from jsonschema import Draft7Validator

                exact_after_edit = Draft7Validator(schema).is_valid(dict(args, finding=prefix))
            else:
                exact_after_edit = False
            calls.append(
                dict(
                    **ident,
                    actor=actor,
                    event=event,
                    request=r["id"],
                    tool_call_id=t["id"],
                    receipt=None,
                    exact_after_edit=exact_after_edit,
                    executed="record_evidence" in a.get("tools", []),
                    kind="pre" if "access" in state else "decision" if follow else "plain",
                    single=len(tools) == 1,
                    index=j,
                    token_cost=r["usage"]["total_tokens"] if len(tools) == 1 else 0,
                    seconds=round(read(f.with_name("snapshot.json"))["service_roundtrip"], 3)
                    if len(tools) == 1
                    else 0,
                    source=src if type(src) is int else None,
                    source_ok="source" not in issues,
                    ref_prefix=prefix,
                    ref_visible=bool(prefix and prefix in allowed),
                    id_only=bool(fid and fid == prefix),
                    decision=args.get("decision")
                    if args.get("decision") in ["adopt", "reject", "defer", "confirm"]
                    else None,
                    changed=args.get("changed") if isinstance(args.get("changed"), bool) else None,
                    gaps="|".join(issues),
                    pending=",".join(state.get("pending_comparison", [])),
                )
            )
    for c in calls:
        tag = feedback.get((c["actor"], c["tool_call_id"]))
        if tag is None:
            tag = "saved_no_followup" if c["event"] in recorded and c["single"] else "no_receipt"
        c["receipt"] = tag
    return sorted(calls, key=lambda c: c["event"] or 0)


def row_data(d, ev, item):
    ident = dict(task=d.name, arm=d.parent.name)

    def of(tag, who):
        return [e for e in ev if e["event_type"] == tag and e["actor"] == who]

    def first(tag, who):
        return next((e["event_id"] for e in of(tag, who)), None)

    a, b = first("initial_assessment", "A"), first("initial_assessment", "B")
    msgs = of("send", "B")
    reports = [x for x in msgs if x["mode"] == "explicit"]
    attachments = [x for x in msgs if x["has_patch"]]
    reg = read(d / "organization.json")["registry"]

    def source(x):
        return any(production(f) for f in reg["items"][x["artifact"]]["files"])

    owner_seen = {f for f, x in reg["receipts"].items() if x["recipient"] == "A" and x["seen"]}
    shared = [
        x for x in reports if any(y["project_version"] == x["project_version"] for y in attachments)
    ]
    first_open = next(
        (x["event_id"] for x in of("context_presented", "A") if x["status"] != "independent"), None
    )
    # Eligibility is checked BEFORE dispatch. A scheduler_batch is emitted AFTER the launched steps return.
    windows = []
    prior_pending = []
    for x in ev:
        if x["event_type"] != "scheduler_batch":
            continue
        batch = x["event_id"]
        if (
            a
            and "A" in x["started_members"]
            and batch > a
            and (not first_open or batch < first_open)
        ):
            windows.append((batch, not prior_pending))
        prior_pending = x["pending"]
    free = next((i for i, idle in windows if idle), None)
    early = [x for x in reports if b and free and b < free and x["event_id"] < free]
    early_files = [x for x in attachments if free and x["event_id"] < free]
    seen = first("presented", "A")
    matched_early = any(
        x["project_version"] == y["project_version"] for x in early for y in early_files
    )
    peer_reviews = of("artifact_review", "B")

    def first_input(m):
        return next(
            (
                x["event_id"]
                for x in ev
                if x["actor"] == m
                and x["event_type"]
                in (
                    "presented",
                    "attachment_presented",
                    "review_presented",
                    "activity_presented",
                    "evidence_presented",
                )
            ),
            None,
        )

    seen_a, seen_b = first_input("A"), first_input("B")
    owner_versions = of("private_snapshot", "A")
    src = [x for x in attachments if source(x)]
    src_already = sum(
        any(
            y["event_id"] < x["event_id"] and y["project_version"] == x["project_version"]
            for y in owner_versions
        )
        for x in src
    )
    actions = [
        v
        for v in reg["receipts"].values()
        if v["author"] == "B" and v["recipient"] == "A" and v["applied"]
    ]
    changed_before = [x for x in of("private_snapshot", "B") if b and x["event_id"] < b]
    applied_events = of("artifact_checkpoint", "A")
    direct = [
        x for x in reports if b and x["event_id"] > b and (not seen_b or x["event_id"] < seen_b)
    ]
    gate = (
        "not_both_ready"
        if not (free and b and b < free)
        else "no_active_report"
        if not early
        else "no_peer_patch"
        if not early_files
        else "check_trees"
    )
    unmatched_sources = [
        x["finding"]
        for x in src
        if not any(
            y["event_id"] < x["event_id"] and y["project_version"] == x["project_version"]
            for y in owner_versions
        )
    ]
    reviews = []
    for e in of("artifact_review", "B") + of("artifact_review", "A"):
        r = e["result"]
        ref = r.get("reference", {})
        p = next(
            (
                x
                for x in ev
                if x["event_type"] == "review_presented" and x.get("source_event") == e["event_id"]
            ),
            {},
        )
        valid = all(x.get("tests") and x["status"] in ("passed", "failed") for x in (r, ref))
        edits = [x for x in of("private_snapshot", "A") if p and x["event_id"] > p["event_id"]]
        reviews.append(
            dict(
                **ident,
                reviewer=e["actor"],
                event=e["event_id"],
                finding=e["target"],
                tree=e["project_version"],
                baseline=ref.get("status"),
                candidate=e["status"],
                target=r["target"],
                valid=valid,
                contrast=valid and r["status"] != ref["status"],
                seen_by=p.get("actor"),
                first_seen=p.get("event_id"),
                current=p.get("status"),
                later_A_snapshot=edits[0]["event_id"] if edits else None,
                export_tree=e["project_version"] == item["tree"],
                code=item["code"],
                delivered=item["success"],
            )
        )
    calls = audit_calls(d, ev, ident)
    sends = [x for x in msgs if x["finding"] in owner_seen]
    editids = [x["event_id"] for x in of("private_snapshot", "A")]
    explicit_seen = [
        reg["receipts"][x["finding"]]["seen"] for x in reports if x["finding"] in owner_seen
    ]
    focus = [c for c in calls if c["actor"] == "A" and c["kind"] == "decision"]
    a_reject = [
        c for c in focus if c["receipt"].startswith("reject") or c["receipt"] == "sdk_validation"
    ]
    report_notes = [
        e for e in of("assessment_note", "A") + of("assessment_note", "B") if e["target"]
    ]
    info = dict(
        **ident,
        code=item["code"],
        submitted=item["delivery"],
        delivered=item["success"],
        stop=item["termination"],
        tokens=item["tokens"],
        seconds=round(item["seconds"], 1),
        freeze_A=a,
        freeze_B=b,
        open_A=first_open,
        candidate_dispatch=free,
        B_frozen_at_dispatch=bool(b and free and b < free),
        early_reports=len(early),
        early_attachments=len(early_files),
        early_matched=matched_early,
        first_B_send=msgs[0]["event_id"] if msgs else None,
        first_A_see=seen,
        B_sent=len(msgs),
        B_seen=len(sends),
        reports=len(reports),
        reports_seen=len(explicit_seen),
        first_explicit_seen=min(explicit_seen, default=None),
        owner_changed_later=bool(explicit_seen and editids and max(editids) > min(explicit_seen)),
        attachments=len(attachments),
        source_attachments=sum(source(x) for x in attachments),
        report_patch_anytime=bool(shared),
        same_packet=any(x["has_patch"] for x in reports),
        source_matched=any(source(x) for x in shared),
        first_message_explicit=bool(msgs and msgs[0]["mode"] == "explicit"),
        first_match_explicit=bool(msgs and msgs[0] in shared and msgs[0]["has_patch"]),
        first_message_patch=bool(msgs and msgs[0]["has_patch"]),
        before_first_A_see=bool(
            seen and any(x["has_patch"] and x["event_id"] < seen for x in reports)
        ),
        matched_after_both=bool(
            a and b and any(x["has_patch"] and x["event_id"] > max(a, b) for x in reports)
        ),
        gate=gate,
        first_tracked_A=seen_a,
        first_tracked_B=seen_b,
        early_exposure=bool(
            (seen_a and (not a or seen_a < a)) or (seen_b and (not b or seen_b < b))
        ),
        B_edited_before_freeze=bool(changed_before),
        independent_reports=len(direct),
        independent_reports_seen=sum(x["finding"] in owner_seen for x in direct),
        first_active_report_before_A_input=bool(
            reports and seen_a and reports[0]["event_id"] < seen_a
        ),
        paired_before_any_tracked_A_input=bool(
            seen_a and any(x["has_patch"] and x["event_id"] < seen_a for x in reports)
        ),
        source_already_at_owner=src_already,
        unmatched="|".join(unmatched_sources),
        all_applied=len(actions),
        all_final=sum(bool(x["files_in_export"]) for x in actions),
        repeat_conflict=sum(
            x["status"] == "conflict" and x.get("reason") == "already present"
            for x in applied_events
        ),
        conflict=sum(x["status"] == "conflict" for x in applied_events),
        peer_review=len(peer_reviews),
        owner_notes=sum(n["actor"] == "A" for n in report_notes),
        peer_notes=sum(n["actor"] == "B" for n in report_notes),
        owner_attempts=len(focus),
        owner_rejected=len(a_reject),
        rejected_request_tokens=sum(c["token_cost"] for c in a_reject),
        rejected_model_seconds=round(sum(c["seconds"] for c in a_reject), 2),
        official_production_bundles=item["counts"].get("products", 0),
        applied=item["counts"].get("applied", 0),
        retained=item["counts"].get("retained", 0),
    )
    products = []
    for key, x in reg["items"].items():
        if x["author"] != "B" or not any(production(path) for path in x["files"]):
            continue
        original = next(
            (
                v["event_id"]
                for v in owner_versions
                if v["event_id"] < x["created"] and v["project_version"] == x["tree"]
            ),
            None,
        )
        imports = [
            v
            for v in reg["checkpoints"]
            if v["kind"] == "applied"
            and v["actor"] == "B"
            and v["tree"] == x["tree"]
            and reg["receipts"][v["finding"]]["author"] == "A"
        ]
        products.append(
            dict(
                **ident,
                artifact=key,
                tree=x["tree"],
                created=x["created"],
                owner_prior_snapshot=original,
                source_ids="|".join(v["finding"] for v in imports),
                apply_events="|".join(str(v["event"]) for v in imports),
                sends=len(x["deliveries"]),
            )
        )
    return info, reviews, calls, products


def main():
    OUT.mkdir(exist_ok=True)
    metrics = read(RUN / "metrics.json")
    assert not metrics["issues"] and read(RUN / "paired_next.json")["jobs"] == []
    rows = []
    products = []
    reviews = []
    calls = []
    for r in metrics["rows"]:
        if not r["complete"]:
            continue
        d = RUN / "generation" / r["arm"] / r["task"]
        ev = read(d / "timeline.json")
        info, v, c, files = row_data(d, ev, r)
        products.extend(files)
        rows.append(info)
        reviews.extend(v)
        calls.extend(c)
    save("products", products)
    save("positions", rows)
    save("reviews", reviews)
    save("tool_calls", calls)
    for g in ("B0", "B1", "B2"):
        notes = [c for c in calls if c["arm"].startswith(g)]
        cases = [r for r in rows if r["arm"].startswith(g)]
        known = metrics["behavior"][g]
        assert len(cases) == metrics["closed"][g]["scored"]
        assert sum(x["owner_notes"] + x["peer_notes"] for x in cases) == known.get(
            "dispositions", 0
        )
        print(g, len(cases), Counter(x["receipt"] for x in notes))
    assert not any(x["early_exposure"] for x in rows if x["arm"].startswith(("B1", "B2")))
    assert not any(x["early_matched"] for x in rows if x["arm"].startswith("B2"))


if __name__ == "__main__":
    main()
