"""Versioned observations. Model choices, runtime receipts and official outcomes stay separate."""

from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
from statistics import mean
import json

from audit_v353_final import production
from measure_v351 import load
from measure_v356 import outcomes, count, paired, ratio


def signature(obj):
    return sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def trace(events, org, term, code):
    opening = next(e for e in events if e["event_type"] == "opening")
    graph = opening["graph"]
    lead = graph["integrator"]
    members = [x["member"] for x in graph["team"]]
    tree = term["tree"]
    counts = Counter()
    stats = defaultdict(Counter)
    scopes = defaultdict(set)
    attempts = []
    review = []
    deliveries = org["registry"]["receipts"]
    items = org["registry"]["items"]
    checkpoints = org["registry"]["checkpoints"]
    valid = []
    decisions = []
    blocked = []
    chronology = []
    explicit = set()
    for e in events:
        kind = e["event_type"]
        m = e["actor"]
        i = e["event_id"]
        if kind == "review":
            review.append(e)
        if kind == "assessment":
            if e["attempt"] == 1:
                attempts.append([])
            attempts[-1].append(e)
            decisions.append(
                dict(
                    event=i,
                    stage=e["snapshot"]["stage"],
                    status=e["status"],
                    attempt=e["attempt"],
                    decision=e.get("decision", {}).get("action"),
                    order=e.get("decision", {}).get("order"),
                    focus=e.get("decision", {}).get("focus_events"),
                    tokens=e["tokens"],
                    seconds=max(0, e["event_time"] - e["started"]),
                )
            )
        if kind == "action":
            stats[m].update(actions=1, tokens=e["tokens"])
            counts.update(e.get("interventions", []))
        if kind == "file_view_attempt" and e.get("path"):
            scopes[m].add(e["path"])
        if kind == "private_snapshot":
            stats[m]["versions"] += 1
        if kind == "input_request":
            blocked.append(
                dict(
                    sender=m,
                    recipient=e["target"],
                    event=i,
                    finding=e["finding"],
                    product=e["product"],
                    status=e["status"],
                )
            )
        if kind == "send":
            stats[m]["sent"] += 1
            if e["mode"] == "explicit":
                explicit.add(e["finding"])
        if kind == "check_result" and e.get("tests") and e["status"] in ("passed", "failed"):
            valid.append(e)
            stats[m]["checks"] += 1
        if kind == "owner_seal":
            assert e["project_version"] == tree and m == lead
            counts["sealed"] += 1
        if kind == "graph_commit" and e["operations"] == ["SET_SCHEDULE"]:
            who = e["order"][0]
            next_batch = next((v for v in events[i:] if v["event_type"] == "scheduler_batch"), {})
            counts["priority"] += 1
            counts["missed_priority"] += int(
                next_batch.get("started_members") != [who] or len(e["ready"]) <= 1
            )
        if kind in (
            "send",
            "presented",
            "attachment_presented",
            "artifact_checkpoint",
            "file_view_attempt",
            "check_result",
            "session_end",
            "graph_commit",
            "input_request",
            "owner_seal",
        ):
            chronology.append(
                dict(
                    event=i,
                    seconds=round(e["event_time"] - events[0]["event_time"], 3),
                    kind=kind,
                    actor=m,
                    target=e.get("target"),
                    finding=e.get("finding"),
                    version=e.get("project_version"),
                    path=e.get("path"),
                    status=e["status"],
                    origin="worker"
                    if kind in ("file_view_attempt", "send")
                    and (kind != "send" or e.get("mode") == "explicit")
                    else "controller",
                )
            )
    assert bool(counts["sealed"]) == term["finished"]
    counts.update(
        windows=len(attempts),
        first_pass=sum(q[0]["status"] in ("accepted", "selected") for q in attempts),
        valid_decisions=sum(q[-1]["status"] in ("accepted", "selected") for q in attempts),
        reviews=len(review),
        invalid_calls=sum(x["status"] == "invalid" for x in decisions),
        policy_calls=len(decisions),
        policy_tokens=sum(x["tokens"] for x in decisions),
        policy_seconds=sum(x["seconds"] for x in decisions),
        failed_commits=sum(e["event_type"] == "commit_failed" for e in events),
        fallback=int(opening["status"] == "fixed" and bool(decisions)),
    )
    for v in checkpoints:
        if v["kind"] in ("created", "reverted"):
            scopes[v["actor"]].update(v["paths"])
    pairs = []
    for a, b in combinations(members, 2):
        if scopes[a] and scopes[b]:
            pairs.append(len(scopes[a] & scopes[b]) / len(scopes[a] | scopes[b]))
    counts["overlap_pairs"] = len(pairs)
    counts["overlap_sum"] = sum(pairs)
    seen = set()
    for e in valid:
        k = (e["project_version"], e.get("test_target") or e.get("invocation"), e["status"])
        if k[1]:
            if k in seen:
                counts["repeated_checks"] += 1
            seen.add(k)
    owner_checks = [e for e in valid if e["actor"] == lead and e["project_version"] == tree]
    counts.update(
        checks=len(valid),
        owner_verified=bool(owner_checks),
        owner_pass=any(e["status"] == "passed" for e in owner_checks),
    )
    products = {}
    for fid, r in deliveries.items():
        item = items[r["artifact"]]
        if r["author"] == lead:
            continue
        src = {p: h for p, h in item["files"].items() if production(p)}
        if not src:
            if not item["files"] and fid in explicit:
                counts.update(reports=1, reported_use=int(bool(r.get("reported_use"))))
            continue
        key = signature(src)
        record = products.setdefault(
            key,
            dict(
                producers=[],
                links=[],
                shown=False,
                applied=False,
                integrated=False,
                retained=False,
                owner_pass_after=False,
                verified=False,
            ),
        )
        if r["author"] not in record["producers"]:
            record["producers"].append(r["author"])
        record["links"].append(fid)
        record["shown"] |= bool(r["file_seen"])
        record["applied"] |= bool(r["applied"])
        record["integrated"] |= bool(r["integrated"])
        if (
            r["integrated"]
            and r["recipient"] == lead
            and src.items() <= org["registry"]["current_files"].get(lead, {}).items()
        ):
            record["retained"] = True
            record["owner_pass_after"] |= any(
                c["event_id"] > r["integrated"] and c["status"] == "passed" for c in owner_checks
            )
            record["verified"] = record["owner_pass_after"] and code is True
    for rec in products.values():
        counts["products"] += 1
        for name in ("shown", "applied", "integrated", "retained", "owner_pass_after", "verified"):
            counts[name] += int(rec[name])
        if rec["verified"] and len(rec["producers"]) == 1:
            stats[rec["producers"][0]]["unique_verified"] += 1
    # Dependence on opening edges and later worker requests have different origins.
    for p in graph["team"]:
        for edge in p["needs"]:
            if edge["wait"] != "hard":
                continue
            answers = [
                r
                for r in deliveries.values()
                if r["author"] == edge["producer"]
                and r["recipient"] == p["member"]
                and (
                    bool(items[r["artifact"]]["files"])
                    if edge["kind"] == "patch"
                    else events[r["sent"] - 1].get("mode") == "explicit"
                )
            ]
            counts.update(initial_hard=1, initial_presented=any(r["seen"] for r in answers))
    for b in blocked:
        if b["status"] != "waiting":
            continue
        response = next(
            (
                e
                for e in events[b["event"] :]
                if e["event_type"] == "send"
                and e["actor"] == b["recipient"]
                and e["target"] == b["sender"]
                and (
                    e.get("reply_to") == b["finding"]
                    if b["product"] == "report"
                    else e.get("has_patch")
                )
            ),
            None,
        )
        b["answer_event"] = response["event_id"] if response else None
        b["presented"] = bool(response and deliveries[response["finding"]]["seen"])
        counts.update(blockers=1, returned=b["presented"])
    for m in members:
        if m != lead:
            counts["peers"] += 1
            counts["no_observed_product"] += int(
                not (stats[m]["checks"] or stats[m]["versions"] or stats[m]["sent"])
            )
    return dict(
        size=len(members),
        opening=graph,
        counts=counts,
        workers=stats,
        decisions=decisions,
        products=products,
        blockers=blocked,
        events=chronology,
    )


def cell(root, iid, arm, plan):
    d = root / "generation" / arm / iid
    meta = load(d / "arm.json")
    term = load(d / "terminal.json")
    grade = load(root / "scores" / arm / iid / "score.json")
    usage = count(d)
    tokens = usage["inputs"] + usage["outputs"]
    result = dict(
        task=iid,
        arm=arm,
        group=plan["arms"][arm]["group"],
        seed=plan["arms"][arm]["seed"],
        **outcomes(term, grade),
        termination=term.get("termination"),
        reason=grade.get("reason"),
        seconds=meta.get("seconds"),
        tokens=tokens,
        usage=usage,
        complete=False,
    )
    if not term:
        return result
    assert tokens == term["tokens"] <= plan["team_tokens"]
    raw = load(d / "prediction.json")["model_patch"].encode("utf8", "surrogateescape")
    assert sha256(raw).hexdigest() == term["digest"]
    facts = trace(load(d / "timeline.json"), load(d / "organization.json"), term, result["code"])
    result.update(
        size=facts["size"],
        counts=facts["counts"],
        complete=True,
        tree=term["tree"],
        patch=term["digest"],
    )
    return dict(result, facts=facts)


def aggregate(rows):
    c = Counter()
    for row in rows:
        c.update(row.get("counts", {}))
    q = sum(r["success"] is True for r in rows)
    tokens = sum(r["tokens"] for r in rows)
    return dict(
        planned=len(rows),
        closed=sum(r["complete"] for r in rows),
        scored=sum(r["code"] is not None for r in rows),
        code=sum(r["code"] is True for r in rows),
        submitted=sum(r["delivery"] is True for r in rows),
        correct=q,
        tokens=tokens,
        mean_tokens=mean(r["tokens"] for r in rows),
        tokens_per_success=ratio(tokens, q),
        seconds_per_success=ratio(sum(r.get("seconds") or 0 for r in rows), q),
        counts=c,
        first_pass=ratio(c["first_pass"], c["windows"]),
        valid=ratio(c["valid_decisions"], c["windows"]),
        average_decision_seconds=ratio(c["policy_seconds"], c["windows"]),
        scope_overlap=ratio(c["overlap_sum"], c["overlap_pairs"]),
        observed_absence=ratio(c["no_observed_product"], c["peers"]),
        adoption=ratio(c["applied"], c["products"]),
        retention=ratio(c["retained"], c["products"]),
        useful_proxy=ratio(c["verified"], c["products"]),
    )


def measure(root, plan):
    groups = defaultdict(list)
    sizes = defaultdict(list)
    rows = []
    errors = []
    for iid, arm in plan["jobs"]:
        try:
            row = cell(root, iid, arm, plan)
        except Exception as exc:
            errors.append([iid, arm, type(exc).__name__, str(exc)[:200]])
            row = dict(
                task=iid,
                arm=arm,
                seed=plan["arms"][arm]["seed"],
                group=plan["arms"][arm]["group"],
                tokens=0,
                code=None,
                delivery=None,
                success=None,
                complete=False,
            )
        if row.get("facts"):
            (root / "generation" / arm / iid / "evidence.json").write_text(
                json.dumps(row.pop("facts"), ensure_ascii=False)
            )
            sizes[(row["group"], row["size"])].append(row)
        groups[row["group"]].append(row)
        rows.append(row)
    return dict(
        rows=rows,
        errors=errors,
        groups={g: aggregate(v) for g, v in groups.items()},
        size_strata={f"{g}/{n}": aggregate(v) for (g, n), v in sizes.items()},
        paired={
            f"{a}-{b}": {k: paired(rows, a, b, k) for k in ("code", "delivery", "success")}
            for a, b in (("A3", "A2"), ("A3", "A1"), ("A3", "A0"), ("A1", "A0"))
        },
    )
