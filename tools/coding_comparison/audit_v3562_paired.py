"""Offline matched-seed review. No queue imports, model calls, or writes to run folders."""

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from audit_v353_final import production
from measure_v351 import load
from measure_v3562 import cell

ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / "runs/local-v356r2"
OUT = ROOT / "artifacts/local-v356r2-review"


def audit(iid, arm, plan):
    r = cell(LOCAL, iid, arm, plan)
    assert r["complete"] and isinstance(r["code"], bool), (iid, arm)
    p = LOCAL / "generation" / arm / iid
    events = load(p / "timeline.json")
    registry = load(p / "organization.json")["registry"]
    g = r["facts"]["opening"]
    lead = g["integrator"]
    owner = Counter()
    rest = Counter()
    for f in p.glob("calls/*/*/response.json"):
        m = f.parents[1].name
        if m != "OSA":
            u = load(f)["usage"]
            (owner if m == lead else rest).update(tokens=u["total_tokens"], calls=1)
    assert owner["tokens"] + rest["tokens"] + r["usage"]["osa_tokens"] == r["tokens"]
    checks = [
        e
        for e in events
        if e["event_type"] == "check_result"
        and e.get("tests")
        and e["status"] in ("passed", "failed")
    ]
    final = [e for e in checks if e["project_version"] == r["tree"]]
    sent = [e for e in events if e["event_type"] == "send"]
    reports = [e for e in sent if e["target"] == lead and e["mode"] == "explicit"]
    rr = [registry["receipts"][e["finding"]] for e in reports]
    sources = defaultdict(set)
    for rec in registry["checkpoints"]:
        if rec["kind"] in ("created", "reverted"):
            sources[rec["actor"]].update(f for f in rec["paths"] if production(f))
    contributors = [m for m in sources if m != lead and sources[m]]
    # Separate version equality from provenance, and private edits from actual deliveries.
    peer_edits = set().union(*(sources[m] for m in contributors))
    owner_edits = sources.get(lead, set())
    attachments = [
        v
        for v in registry["receipts"].values()
        if v["author"] == lead
        and any(production(x) for x in registry["items"][v["artifact"]]["files"])
    ]
    d = r["counts"]
    decisions = r["facts"]["decisions"]
    update = [x for x in decisions if x["stage"] == "update"]
    roles = {v["member"]: v["role"] for v in g["team"]}
    verifiers = {m for m in roles if roles[m] == "verify" and m != lead}
    with_source = {
        rec["recipient"]
        for rec in registry["receipts"].values()
        if rec["seen"]
        and any(production(path) for path in registry["items"][rec["artifact"]]["files"])
    }
    calls = {
        q["id"]: q["choices"][0]["message"].get("tool_calls") or []
        for f in p.glob("calls/OSA/*/response.json")
        for q in [load(f)]
    }
    policy = Counter()
    prior = None
    for e in events:
        if e["event_type"] != "assessment" or e["snapshot"]["stage"] != "update":
            continue
        if e["attempt"] == 1:
            prior = None
            policy["update_windows"] += 1
            policy["update_first_ok"] += int(e["status"] == "accepted")
        if e["status"] == "accepted":
            op = e["decision"]["action"]
            policy["update_ok"] += 1
            policy["keep_ok"] += int(op == "KEEP")
            if prior and op == "SET_SCHEDULE":
                policy["retry_priority_after_" + prior] += 1
        if e.get("reason", "").startswith("Keep all assignments"):
            raw = calls[e["request"]]
            assert any(x["function"]["name"] == "KEEP" for x in raw)
            prior = "solo_keep" if len(raw) == 1 else "mixed_keep"
            policy["keep_rejected"] += 1
            if len(raw) == 1 and sorted(json.loads(raw[0]["function"]["arguments"])) == ["reason"]:
                policy["keep_only_reason"] += 1
    tests = list((LOCAL / "scores" / arm / iid).rglob("report.json"))
    assert len(tests) <= 1
    ts = load(tests[0])[iid]["tests_status"] if tests else {}
    return dict(
        task=iid,
        arm=arm,
        size=r["size"],
        owner=lead,
        owner_role=roles[lead],
        fallback=d["fallback"],
        code=int(r["code"]),
        submitted=int(r["delivery"]),
        delivered=int(r["success"]),
        stop=r["termination"],
        seconds=round(r["seconds"], 1),
        tokens=r["tokens"],
        owner_tokens=owner["tokens"],
        peer_tokens=rest["tokens"],
        osa_tokens=r["usage"]["osa_tokens"],
        owner_calls=owner["calls"],
        peer_calls=rest["calls"],
        policy_calls=len(decisions),
        decision_windows=d["windows"],
        first_pass=d["first_pass"],
        update_calls=len(update),
        priority=d["priority"],
        missed_priority=d["missed_priority"],
        **{
            k: policy[k]
            for k in (
                "update_windows",
                "update_first_ok",
                "update_ok",
                "keep_ok",
                "keep_rejected",
                "keep_only_reason",
                "retry_priority_after_solo_keep",
                "retry_priority_after_mixed_keep",
            )
        },
        scoped_members=sum(bool(a["scope"]) for a in g["team"]),
        peer_verifiers=len(verifiers),
        verifier_named_checks=sum(
            a["check"] != "none" for a in g["team"] if a["member"] in verifiers
        ),
        verifier_needs=sum(bool(a["needs"]) for a in g["team"] if a["member"] in verifiers),
        verifiers_shown_source=len(verifiers & with_source),
        verifier_final_checks=sum(e["actor"] in verifiers for e in final),
        verifier_priorities=sum(
            e["order"][0] in verifiers for e in events if e["event_type"] == "graph_commit"
        ),
        owner_priorities=sum(
            e["order"][0] == lead for e in events if e["event_type"] == "graph_commit"
        ),
        all_checks=len(checks),
        owner_final_pass=int(d["owner_pass"]),
        owner_base_and_final_pass=int(
            any(
                e["actor"] == lead
                and e["status"] == "passed"
                and (e.get("reference") or {}).get("status") == "passed"
                for e in final
            )
        ),
        peer_checks=sum(e["actor"] != lead for e in checks),
        peer_final_check=sum(e["actor"] != lead for e in final),
        peer_final_pass=sum(e["actor"] != lead and e["status"] == "passed" for e in final),
        peer_final_check_after_last_owner_change=sum(
            e["actor"] != lead
            and e["event_id"]
            > max(
                (
                    v["event_id"]
                    for v in events
                    if v["event_type"] == "private_snapshot" and v["actor"] == lead
                ),
                default=0,
            )
            for e in final
        ),
        sends=len(sent),
        explicit_to_owner=len(rr),
        seen_explicit=sum(bool(v["seen"]) for v in rr),
        adopted_explicit=sum(bool(v["reported_use"]) for v in rr),
        owner_source_transfers=len(attachments),
        owner_source_received=sum(bool(v["seen"]) for v in attachments),
        distinct_peer_editors=len(contributors),
        peer_edit_files=len(peer_edits),
        owner_edit_files=len(owner_edits),
        common_edit_files=len(owner_edits & peer_edits),
        products=d["products"],
        shown=d["shown"],
        applied=d["applied"],
        integrated=d["integrated"],
        retained=d["retained"],
        verified=d["verified"],
        initial_hard=d["initial_hard"],
        blockers=d["blockers"],
        returned=d["returned"],
        unread=len(load(p / "terminal.json")["unread"]),
        new_fail=len(ts["FAIL_TO_PASS"]["failure"]) if ts else None,
        old_fail=len(ts["PASS_TO_PASS"]["failure"]) if ts else None,
        empty=int(r["reason"] == "empty_candidate"),
        patch=r["patch"],
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, choices=(356, 357), default=356)
    seed = parser.parse_args().seed
    plan = load(ROOT / "artifacts/local-v356r2/protocol.json")
    rows = [audit(iid, arm, plan) for iid, arm in plan["jobs"] if plan["arms"][arm]["seed"] == seed]
    assert len(rows) == len(set((r["task"], r["arm"]) for r in rows)) == 48
    OUT.mkdir(exist_ok=True)
    with (OUT / f"pairs-{seed}.csv").open("w") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["task"], r["arm"])))


if __name__ == "__main__":
    main()
